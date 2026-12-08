# Copyright (c) 2026, Clothing ERP Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from warehouse_erp.security import is_warehouse_admin


class WarehouseLocationAllocation(Document):
    def validate(self):
        if not is_warehouse_admin():
            frappe.throw(
                _("Only a Clothing Business Administrator can manage Warehouse Location Allocations."),
                frappe.PermissionError,
            )

        self.assigned_by = self.assigned_by or frappe.session.user
        self.assigned_on = self.assigned_on or now_datetime()

        if self.status == "Active":
            dup_wh = frappe.db.exists(
                "Warehouse Location Allocation",
                {"warehouse": self.warehouse, "status": "Active", "name": ["!=", self.name]},
            )
            if dup_wh:
                frappe.throw(
                    _("Warehouse {0} already has an Active allocation ({1}).").format(self.warehouse, dup_wh)
                )

            seen_territories = set()
            for row in self.get("territories") or []:
                if row.territory in seen_territories:
                    frappe.throw(_("Duplicate territory {0} in this allocation.").format(row.territory))
                seen_territories.add(row.territory)

                conflict = frappe.db.sql(
                    """
                    SELECT wla.name, wla.warehouse
                    FROM `tabWarehouse Territory Link` wtl
                    JOIN `tabWarehouse Location Allocation` wla ON wla.name = wtl.parent
                    WHERE wtl.territory = %s
                      AND wla.status = 'Active'
                      AND wla.name != %s
                    LIMIT 1
                    """,
                    (row.territory, self.name or ""),
                    as_dict=True,
                )
                if conflict:
                    frappe.throw(
                        _("Territory {0} is already allocated to Warehouse {1} ({2}).").format(
                            row.territory, conflict[0].warehouse, conflict[0].name
                        )
                    )

        seen_locs = set()
        for row in self.get("locations") or []:
            if row.location_warehouse == self.warehouse:
                frappe.throw(_("Primary warehouse {0} cannot be added as its own sub-location.").format(self.warehouse))
            if row.location_warehouse in seen_locs:
                frappe.throw(_("Duplicate sub-location {0}.").format(row.location_warehouse))
            seen_locs.add(row.location_warehouse)

    def on_update(self):
        self._sync_warehouse_permissions()

    def after_delete(self):
        self._sync_warehouse_permissions(force_remove=True)

    def _sync_warehouse_permissions(self, force_remove=False):
        if not self.warehouse_manager:
            return

        target_warehouses = set()
        if not force_remove and self.status == "Active":
            if self.warehouse:
                target_warehouses.add(self.warehouse)
            for row in self.get("locations") or []:
                if row.location_warehouse:
                    target_warehouses.add(row.location_warehouse)

        # Also keep warehouses from any other Active allocations for this manager
        other_active = frappe.get_all(
            "Warehouse Location Allocation",
            filters={
                "warehouse_manager": self.warehouse_manager,
                "status": "Active",
                "name": ["!=", self.name],
            },
            fields=["name", "warehouse"],
        )
        for alloc in other_active:
            if alloc.warehouse:
                target_warehouses.add(alloc.warehouse)
            for loc in frappe.get_all(
                "Warehouse Sub Location",
                filters={"parent": alloc.name},
                pluck="location_warehouse",
            ):
                if loc:
                    target_warehouses.add(loc)

        existing = frappe.get_all(
            "User Permission",
            filters={"user": self.warehouse_manager, "allow": "Warehouse"},
            fields=["name", "for_value"],
        )
        existing_map = {row.for_value: row.name for row in existing}

        for wh in target_warehouses:
            if wh not in existing_map:
                frappe.get_doc(
                    {
                        "doctype": "User Permission",
                        "user": self.warehouse_manager,
                        "allow": "Warehouse",
                        "for_value": wh,
                        "apply_to_all_doctypes": 1,
                    }
                ).insert(ignore_permissions=True)

        for wh, perm_name in existing_map.items():
            if wh not in target_warehouses:
                frappe.delete_doc("User Permission", perm_name, ignore_permissions=True, force=True)
