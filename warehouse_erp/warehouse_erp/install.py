"""Idempotent role and permission provisioning for Warehouse ERP."""

import os
import frappe
from warehouse_erp.roles import (
    ALL_ROLES,
    LEGACY_ROLE_WAREHOUSE_OPERATOR,
    ROLE_BUSINESS_ADMIN,
    ROLE_WAREHOUSE_MANAGER,
)


def _sync_standard_docperms(doctype):
    """If Custom DocPerm is used for a DocType, ensure all standard DocPerms from
    doctype metadata are present so native roles (Stock User, Stock Manager,
    System Manager, etc.) never lose baseline permissions."""
    if not frappe.db.exists("DocType", doctype):
        return
    standard_perms = frappe.get_all(
        "DocPerm",
        filters={"parent": doctype},
        fields=[
            "role", "permlevel", "read", "write", "create", "delete",
            "submit", "cancel", "amend", "report", "export", "import",
            "share", "print", "email", "select", "if_owner"
        ],
    )
    if not standard_perms:
        return

    existing_custom = {
        (d.role, d.permlevel, d.if_owner)
        for d in frappe.get_all(
            "Custom DocPerm",
            filters={"parent": doctype},
            fields=["role", "permlevel", "if_owner"],
        )
    }

    for sp in standard_perms:
        key = (sp.role, sp.permlevel, sp.if_owner)
        if key not in existing_custom:
            cd = frappe.new_doc("Custom DocPerm")
            cd.parent = doctype
            cd.parenttype = "DocType"
            cd.parentfield = "permissions"
            for field, val in sp.items():
                if hasattr(cd, field):
                    setattr(cd, field, val)
            cd.insert(ignore_permissions=True)
            existing_custom.add(key)
        else:
            existing_name = frappe.db.get_value(
                "Custom DocPerm",
                {"parent": doctype, "role": sp.role, "permlevel": sp.permlevel, "if_owner": sp.if_owner},
            )
            if existing_name:
                doc = frappe.get_doc("Custom DocPerm", existing_name)
                changed = False
                for field, val in sp.items():
                    if val and hasattr(doc, field) and not getattr(doc, field):
                        setattr(doc, field, 1)
                        changed = True
                if changed:
                    doc.save(ignore_permissions=True)


def _ensure_custom_docperm(doctype, role, actions, permlevel=0):
    if not frappe.db.exists("DocType", doctype) or not frappe.db.exists("Role", role):
        return
    _sync_standard_docperms(doctype)
    existing = frappe.get_all(
        "Custom DocPerm",
        filters={"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": 0},
        fields=["name"] + [f"{a}" for a in actions if a in {
            "read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email", "share"
        }],
    )
    if existing:
        doc = frappe.get_doc("Custom DocPerm", existing[0].name)
        changed = False
        for action in actions:
            if hasattr(doc, action) and not getattr(doc, action):
                setattr(doc, action, 1)
                changed = True
        if changed:
            doc.save(ignore_permissions=True)
        return
    values = {
        "doctype": "Custom DocPerm",
        "parent": doctype,
        "parenttype": "DocType",
        "parentfield": "permissions",
        "role": role,
        "permlevel": permlevel,
        "if_owner": 0,
    }
    for action in actions:
        values[action] = 1
    frappe.get_doc(values).insert(ignore_permissions=True)


def ensure_warehouse_erp_sidebar():
    """Ensure standard Warehouse ERP sidebar is imported and up-to-date."""
    sidebar_file = os.path.join(
        os.path.dirname(__file__),
        "warehouse_erp",
        "sidebar",
        "warehouse_erp",
        "warehouse_erp.json",
    )
    if os.path.exists(sidebar_file):
        frappe.modules.import_file.import_file_by_path(sidebar_file, force=True, ignore_version=True)


def ensure_custom_fields():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(
        {
            "Pick List": [
                {
                    "fieldname": "custom_wave_id",
                    "label": "Wave ID",
                    "fieldtype": "Data",
                    "insert_after": "parent_warehouse",
                    "in_list_view": 1,
                    "in_standard_filter": 1,
                    "description": "Identifier for the picking wave batch.",
                },
                {
                    "fieldname": "custom_route_id",
                    "label": "Route ID",
                    "fieldtype": "Data",
                    "insert_after": "custom_wave_id",
                    "in_list_view": 1,
                    "in_standard_filter": 1,
                    "description": "Destination route / geographical delivery run.",
                },
            ],
            "Delivery Note": [
                {
                    "fieldname": "custom_wave_id",
                    "label": "Wave ID",
                    "fieldtype": "Data",
                    "insert_after": "customer",
                    "in_list_view": 1,
                    "in_standard_filter": 1,
                },
                {
                    "fieldname": "custom_route_id",
                    "label": "Route ID",
                    "fieldtype": "Data",
                    "insert_after": "custom_wave_id",
                    "in_list_view": 1,
                    "in_standard_filter": 1,
                },
                {
                    "fieldname": "custom_delivery_handoff",
                    "label": "Delivery Handoff",
                    "fieldtype": "Link",
                    "options": "Delivery Handoff",
                    "insert_after": "transporter_name",
                    "read_only": 1,
                    "no_copy": 1,
                },
                {
                    "fieldname": "custom_billing_invoice",
                    "label": "Prepared Billing Invoice",
                    "fieldtype": "Link",
                    "options": "Sales Invoice",
                    "insert_after": "custom_delivery_handoff",
                    "read_only": 1,
                    "no_copy": 1,
                },
            ],
            "Packing Slip": [
                {
                    "fieldname": "custom_package_barcode",
                    "label": "Package Barcode",
                    "fieldtype": "Data",
                    "insert_after": "to_case_no",
                    "in_list_view": 1,
                },
                {
                    "fieldname": "custom_length",
                    "label": "Length (cm)",
                    "fieldtype": "Float",
                    "insert_after": "gross_weight_uom",
                },
                {
                    "fieldname": "custom_width",
                    "label": "Width (cm)",
                    "fieldtype": "Float",
                    "insert_after": "custom_length",
                },
                {
                    "fieldname": "custom_height",
                    "label": "Height (cm)",
                    "fieldtype": "Float",
                    "insert_after": "custom_width",
                },
                {
                    "fieldname": "custom_dimension_uom",
                    "label": "Dimension UOM",
                    "fieldtype": "Data",
                    "default": "cm",
                    "insert_after": "custom_height",
                },
            ],
        }
    )


def after_install():
    ensure_custom_fields()
    for role in ALL_ROLES:
        if not frappe.db.exists("Role", role["role_name"]):
            frappe.get_doc(
                {
                    "doctype": "Role",
                    "role_name": role["role_name"],
                    "desk_access": 1,
                    "is_custom": 1,
                }
            ).insert(ignore_permissions=True)

    for dt in ("Warehouse", "Pick List", "Delivery Note", "Stock Entry", "Packing Slip", "Delivery Handoff", "Serial and Batch Bundle"):
        _sync_standard_docperms(dt)
        _ensure_custom_docperm(
            dt,
            "System Manager",
            ["read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email", "share"],
        )
        _ensure_custom_docperm(
            dt,
            ROLE_BUSINESS_ADMIN,
            ["read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email", "share"],
        )

    for role in ALL_ROLES:
        name = role["role_name"]
        if name == ROLE_WAREHOUSE_MANAGER:
            _ensure_custom_docperm("Warehouse", name, ["read", "report", "print"])
            _ensure_custom_docperm("Pick List", name, ["read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email"])
            _ensure_custom_docperm("Delivery Note", name, ["read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email"])
            _ensure_custom_docperm("Stock Entry", name, ["read", "write", "create", "submit", "cancel", "amend", "delete", "export", "report", "print", "email"])
            _ensure_custom_docperm("Packing Slip", name, ["read", "write", "create", "submit", "delete", "print", "email"])
            _ensure_custom_docperm("Serial and Batch Bundle", name, ["read", "write", "create", "submit"])
            _ensure_custom_docperm("Delivery Handoff", name, ["read", "write", "create"])

    remove_legacy_operator_permissions()
    ensure_warehouse_erp_sidebar()
    frappe.clear_cache()


def remove_legacy_operator_permissions():
    """Remove active custom permissions and role records for the legacy Clothing Warehouse Operator."""
    for dt in ("Warehouse", "Pick List", "Delivery Note", "Stock Entry", "Packing Slip", "Serial and Batch Bundle"):
        perm_names = frappe.get_all(
            "Custom DocPerm",
            filters={"parent": dt, "role": LEGACY_ROLE_WAREHOUSE_OPERATOR},
            pluck="name",
        )
        for perm in perm_names:
            frappe.delete_doc("Custom DocPerm", perm, ignore_permissions=True, force=True)

    for has_role_name in frappe.get_all(
        "Has Role",
        filters={"role": LEGACY_ROLE_WAREHOUSE_OPERATOR},
        pluck="name",
    ):
        frappe.delete_doc("Has Role", has_role_name, ignore_permissions=True, force=True)

    if frappe.db.exists("Role", LEGACY_ROLE_WAREHOUSE_OPERATOR):
        frappe.delete_doc("Role", LEGACY_ROLE_WAREHOUSE_OPERATOR, ignore_permissions=True, force=True)


def migrate_warehouse_operators_to_managers():
    """Migrate legacy Clothing Warehouse Operator users to Clothing Warehouse Manager and revoke operator role."""
    operator_users = frappe.get_all(
        "Has Role",
        filters={"role": LEGACY_ROLE_WAREHOUSE_OPERATOR, "parenttype": "User"},
        pluck="parent",
    )
    for user in set(operator_users):
        if user in {"Administrator", "Guest"} or not frappe.db.exists("User", user):
            continue
        user_roles = set(frappe.get_roles(user))
        user_doc = frappe.get_doc("User", user)
        if ROLE_WAREHOUSE_MANAGER not in user_roles:
            user_doc.add_roles(ROLE_WAREHOUSE_MANAGER)
            frappe.logger("warehouse_erp").info(
                f"Migrated user {user} from {LEGACY_ROLE_WAREHOUSE_OPERATOR} to {ROLE_WAREHOUSE_MANAGER}."
            )
        if LEGACY_ROLE_WAREHOUSE_OPERATOR in user_roles:
            user_doc.remove_roles(LEGACY_ROLE_WAREHOUSE_OPERATOR)
            frappe.logger("warehouse_erp").info(
                f"Removed legacy role {LEGACY_ROLE_WAREHOUSE_OPERATOR} from user {user}."
            )

    remove_legacy_operator_permissions()
    frappe.clear_cache()


def ensure_warehouse_standard_filters():
    """Ensure Warehouse Manager permissions and top-bar standard filters survive bench migrate."""
    name = frappe.db.get_value(
        "Custom DocPerm",
        {"parent": "Sales Order", "role": "Clothing Warehouse Manager", "permlevel": 0},
        "name",
    )
    if name:
        frappe.db.set_value("Custom DocPerm", name, {"read": 1, "select": 1, "report": 1})
    else:
        frappe.get_doc({
            "doctype": "Custom DocPerm",
            "parent": "Sales Order",
            "parenttype": "DocType",
            "parentfield": "permissions",
            "role": "Clothing Warehouse Manager",
            "permlevel": 0,
            "read": 1,
            "select": 1,
            "report": 1,
        }).insert(ignore_permissions=True)

    cust_perm = frappe.db.get_value(
        "Custom DocPerm",
        {"parent": "Customer", "role": "Clothing Warehouse Manager", "permlevel": 0},
        "name",
    )
    if cust_perm:
        frappe.db.set_value("Custom DocPerm", cust_perm, {"select": 1, "read": 0})
    else:
        frappe.get_doc({
            "doctype": "Custom DocPerm",
            "parent": "Customer",
            "parenttype": "DocType",
            "parentfield": "permissions",
            "role": "Clothing Warehouse Manager",
            "permlevel": 0,
            "select": 1,
            "read": 0,
        }).insert(ignore_permissions=True)

    for dt in ("Address", "Contact"):
        perm = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": dt, "role": "Clothing Warehouse Manager", "permlevel": 0},
            "name",
        )
        if perm:
            frappe.db.set_value("Custom DocPerm", perm, {"read": 1, "select": 1})
        else:
            frappe.get_doc({
                "doctype": "Custom DocPerm",
                "parent": dt,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": "Clothing Warehouse Manager",
                "permlevel": 0,
                "read": 1,
                "select": 1,
            }).insert(ignore_permissions=True)

    if frappe.db.exists("DocType", "Return Quarantine"):
        rq_perm = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": "Return Quarantine", "role": "Clothing Warehouse Manager", "permlevel": 0},
            "name",
        )
        if rq_perm:
            frappe.db.set_value("Custom DocPerm", rq_perm, {"read": 1, "select": 1})
        else:
            frappe.get_doc({
                "doctype": "Custom DocPerm",
                "parent": "Return Quarantine",
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": "Clothing Warehouse Manager",
                "permlevel": 0,
                "read": 1,
                "select": 1,
            }).insert(ignore_permissions=True)

    # Show Pieces Delivered in Sales Order and Delivery Note list views
    if not frappe.db.exists("Custom Field", {"dt": "Sales Order", "fieldname": "custom_delivered_qty"}):
        frappe.get_doc({
            "doctype": "Custom Field",
            "dt": "Sales Order",
            "fieldname": "custom_delivered_qty",
            "label": "Pieces Delivered",
            "fieldtype": "Float",
            "insert_after": "total_qty",
            "read_only": 1,
            "in_list_view": 1,
        }).insert(ignore_permissions=True)

    if not frappe.db.exists(
        "Property Setter",
        {"doc_type": "Delivery Note", "field_name": "total_qty", "property": "in_list_view"},
    ):
        frappe.get_doc({
            "doctype": "Property Setter",
            "doctype_or_field": "DocField",
            "doc_type": "Delivery Note",
            "field_name": "total_qty",
            "property": "in_list_view",
            "property_type": "Check",
            "value": "1",
        }).insert(ignore_permissions=True)

    for dt, fields in {
        "Sales Order": ["customer", "status", "territory", "transaction_date"],
        "Pick List": ["customer", "purpose", "parent_warehouse", "status"],
        "Delivery Note": ["customer", "status", "posting_date", "set_warehouse"],
        "Packing Slip": ["delivery_note", "from_case_no"],
        "Stock Entry": ["stock_entry_type", "purpose", "from_warehouse", "to_warehouse", "posting_date"],
        "Warehouse": ["warehouse_name", "parent_warehouse", "warehouse_type", "is_group"],
    }.items():
        for fn in fields:
            frappe.make_property_setter({
                "doctype": dt,
                "fieldname": fn,
                "property": "in_standard_filter",
                "value": "1",
                "property_type": "Check",
            })


def after_migrate():
    after_install()
    migrate_warehouse_operators_to_managers()
    ensure_warehouse_erp_sidebar()
    ensure_warehouse_standard_filters()
    ensure_purchase_receipt_price_privacy()
    try:
        from warehouse_erp.barcode_install import after_install as setup_barcode_erp
    except ImportError:
        setup_barcode_erp = None
    if setup_barcode_erp:
        setup_barcode_erp()


def ensure_purchase_receipt_price_privacy():
    """Restrict buying price/rate/total fields on Purchase Receipt to Admin roles via permlevel 1."""
    pr_fields = (
        "buying_price_list",
        "total",
        "net_total",
        "base_total",
        "base_net_total",
        "taxes_and_charges",
        "total_taxes_and_charges",
        "base_total_taxes_and_charges",
        "grand_total",
        "base_grand_total",
        "rounded_total",
        "base_rounded_total",
        "in_words",
        "base_in_words",
        "discount_amount",
        "additional_discount_percentage",
        "supplier_address",
        "address_display",
        "contact_person",
        "contact_display",
        "contact_mobile",
        "contact_email",
        "shipping_address",
        "shipping_address_display",
        "billing_address",
        "billing_address_display",
        "tc_name",
        "terms",
        "tax_category",
        "taxes",
        "payment_terms_template",
        "payment_schedule",
        "per_billed",
        "billing_status",
    )
    pri_fields = (
        "price_list_rate",
        "base_price_list_rate",
        "rate",
        "base_rate",
        "net_rate",
        "base_net_rate",
        "amount",
        "base_amount",
        "net_amount",
        "base_net_amount",
        "discount_percentage",
        "discount_amount",
        "valuation_rate",
        "billed_amt",
    )

    for dt, fields in (
        ("Purchase Receipt", pr_fields),
        ("Purchase Receipt Item", pri_fields),
        ("Purchase Order", pr_fields + ("advance_paid",)),
        ("Purchase Order Item", pri_fields),
    ):
        meta = frappe.get_meta(dt)
        for fieldname in fields:
            if not meta.has_field(fieldname):
                continue
            frappe.make_property_setter(
                {
                    "doctype": dt,
                    "fieldname": fieldname,
                    "property": "permlevel",
                    "value": "1",
                    "property_type": "Int",
                },
                validate_fields_for_doctype=False,
            )

    # Ensure Warehouse, Admin, Purchase & Accounts roles retain permlevel 0 access on Purchase Receipt
    # (Custom DocPerm overrides core DocPerm completely once any row exists)
    p0_roles = {
        "Clothing Warehouse Manager": {"read": 1, "write": 1, "create": 1, "submit": 1},
        "Clothing Business Administrator": {"read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1, "amend": 1, "delete": 1},
        "System Manager": {"read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1, "amend": 1, "delete": 1},
        "Stock User": {"read": 1, "write": 1, "create": 1, "submit": 1},
        "Stock Manager": {"read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1, "amend": 1},
        "Purchase User": {"read": 1, "write": 1, "create": 1, "submit": 1},
        "Accounts User": {"read": 1},
    }
    for role, perms in p0_roles.items():
        if not frappe.db.exists("Role", role):
            continue
        existing = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": "Purchase Receipt", "role": role, "permlevel": 0},
            "name",
        )
        if not existing:
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": "Purchase Receipt",
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": role,
                    "permlevel": 0,
                    **perms,
                }
            ).insert(ignore_permissions=True)

    # Only Admin roles may read/write permlevel 1 (buying prices) on Purchase Receipt
    for role in ("System Manager", "Clothing Business Administrator"):
        if not frappe.db.exists("Role", role):
            continue
        existing = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": "Purchase Receipt", "role": role, "permlevel": 1},
            "name",
        )
        if not existing:
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": "Purchase Receipt",
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": role,
                    "permlevel": 1,
                    "read": 1,
                    "write": 1,
                }
            ).insert(ignore_permissions=True)

    # Remove any accidental permlevel 1 access for non-admin roles
    non_admin_p1 = frappe.get_all(
        "Custom DocPerm",
        filters={
            "parent": ["in", ["Purchase Receipt", "Purchase Order"]],
            "permlevel": 1,
            "role": ["not in", ["System Manager", "Clothing Business Administrator"]],
        },
        pluck="name",
    )
    for name in non_admin_p1:
        frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True)

    # Allow Warehouse Manager read/write/create on Item (restricted fields enforced in security.py & JS)
    _sync_standard_docperms("Item")
    item_p0 = frappe.db.get_value(
        "Custom DocPerm",
        {"parent": "Item", "role": "Clothing Warehouse Manager", "permlevel": 0},
        "name",
    )
    if item_p0:
        frappe.db.set_value("Custom DocPerm", item_p0, {"read": 1, "write": 1, "create": 1, "select": 1})
    elif frappe.db.exists("Role", "Clothing Warehouse Manager"):
        frappe.get_doc(
            {
                "doctype": "Custom DocPerm",
                "parent": "Item",
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": "Clothing Warehouse Manager",
                "permlevel": 0,
                "read": 1,
                "write": 1,
                "create": 1,
                "select": 1,
            }
        ).insert(ignore_permissions=True)

    # Allow Warehouse Manager read/select on Purchase Order (with permlevel 1 prices hidden) for Get Items From -> PO
    _sync_standard_docperms("Purchase Order")
    po_p0 = frappe.db.get_value(
        "Custom DocPerm",
        {"parent": "Purchase Order", "role": "Clothing Warehouse Manager", "permlevel": 0},
        "name",
    )
    if po_p0:
        frappe.db.set_value("Custom DocPerm", po_p0, {"read": 1, "select": 1})
    elif frappe.db.exists("Role", "Clothing Warehouse Manager"):
        frappe.get_doc(
            {
                "doctype": "Custom DocPerm",
                "parent": "Purchase Order",
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": "Clothing Warehouse Manager",
                "permlevel": 0,
                "read": 1,
                "select": 1,
            }
        ).insert(ignore_permissions=True)

    for admin_role in ("System Manager", "Clothing Business Administrator"):
        if not frappe.db.exists("Role", admin_role):
            continue
        if not frappe.db.get_value(
            "Custom DocPerm",
            {"parent": "Purchase Order", "role": admin_role, "permlevel": 1},
            "name",
        ):
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": "Purchase Order",
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": admin_role,
                    "permlevel": 1,
                    "read": 1,
                    "write": 1,
                }
            ).insert(ignore_permissions=True)

    # Warehouse Manager needs read/select on Supplier & Company to create/validate Purchase Receipts
    for link_dt in ("Supplier", "Company"):
        _sync_standard_docperms(link_dt)
        existing_link_perm = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": link_dt, "role": "Clothing Warehouse Manager", "permlevel": 0},
            "name",
        )
        if existing_link_perm:
            frappe.db.set_value("Custom DocPerm", existing_link_perm, {"read": 1, "select": 1})
        elif frappe.db.exists("Role", "Clothing Warehouse Manager"):
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": link_dt,
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": "Clothing Warehouse Manager",
                    "permlevel": 0,
                    "read": 1,
                    "select": 1,
                }
            ).insert(ignore_permissions=True)

    # Link-only select (no full read) for supporting Purchase Receipt defaults without exposing pricing/accounting docs
    for select_dt in (
        "Price List",
        "Cost Center",
        "Tax Category",
        "Terms and Conditions",
        "Supplier Group",
        "Purchase Taxes and Charges Template",
    ):
        _sync_standard_docperms(select_dt)
        existing_sel_perm = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": select_dt, "role": "Clothing Warehouse Manager", "permlevel": 0},
            "name",
        )
        if existing_sel_perm:
            frappe.db.set_value("Custom DocPerm", existing_sel_perm, {"select": 1})
        elif frappe.db.exists("Role", "Clothing Warehouse Manager"):
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": select_dt,
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": "Clothing Warehouse Manager",
                    "permlevel": 0,
                    "select": 1,
                    "read": 0,
                }
            ).insert(ignore_permissions=True)

    # Read-only access to Settings Single DocTypes required by Purchase Receipt Desk controllers
    for settings_dt in ("Buying Settings", "Stock Settings", "Accounts Settings", "GST Settings"):
        if not frappe.db.exists("DocType", settings_dt):
            continue
        _sync_standard_docperms(settings_dt)
        existing_set_perm = frappe.db.get_value(
            "Custom DocPerm",
            {"parent": settings_dt, "role": "Clothing Warehouse Manager", "permlevel": 0},
            "name",
        )
        if existing_set_perm:
            frappe.db.set_value("Custom DocPerm", existing_set_perm, {"read": 1})
        elif frappe.db.exists("Role", "Clothing Warehouse Manager"):
            frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": settings_dt,
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": "Clothing Warehouse Manager",
                    "permlevel": 0,
                    "read": 1,
                }
            ).insert(ignore_permissions=True)

    # Show Ordered Qty (PO) on Purchase Receipt Item so Warehouse can compare received vs bought qty
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(
        {
            "Purchase Receipt Item": [
                {
                    "fieldname": "custom_ordered_qty",
                    "label": "Ordered Qty (PO)",
                    "fieldtype": "Float",
                    "insert_after": "received_qty",
                    "read_only": 1,
                    "in_list_view": 1,
                    "columns": 1,
                }
            ]
        },
        update=True,
    )
