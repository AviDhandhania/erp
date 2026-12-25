"""Server authorization and warehouse assignment restrictions."""
import frappe
from warehouse_erp.roles import (
    ALL_ROLES,
    ROLE_BUSINESS_ADMIN,
    ROLE_WAREHOUSE_MANAGER,
    ROLE_WAREHOUSE_OPERATOR,
)

SUPER_USER_ROLES = {"System Manager", "Administrator"}


def get_current_user(user=None):
    return user or frappe.session.user


def get_user_roles(user=None):
    user = get_current_user(user)
    if not user or user == "Guest":
        return set()
    if user != "Administrator" and not frappe.db.get_value("User", user, "enabled"):
        return set()
    return set(frappe.get_roles(user))


def has_any_role(required_roles, user=None):
    if get_current_user(user) == "Administrator":
        return True
    required = {required_roles} if isinstance(required_roles, str) else set(required_roles)
    return bool(get_user_roles(user) & (required | SUPER_USER_ROLES))


def require_role(allowed_roles, user=None):
    if not has_any_role(allowed_roles, user):
        frappe.throw(frappe._("You do not have permission to access this operation."), frappe.PermissionError)
    return True


def is_warehouse_admin(user=None):
    return has_any_role({ROLE_BUSINESS_ADMIN}, user)


def is_warehouse_manager(user=None):
    return has_any_role({ROLE_BUSINESS_ADMIN, ROLE_WAREHOUSE_MANAGER}, user)


def is_warehouse_operator(user=None):
    # Deprecated: alias to is_warehouse_manager for backward compatibility;
    # Clothing Warehouse Operator role is retired and no longer grants access.
    return is_warehouse_manager(user)


def has_warehouse_app_access():
    return has_any_role({r["role_name"] for r in ALL_ROLES})


def assigned_warehouses(user=None):
    """Return permitted warehouses from native User Permissions, including permitted descendants."""
    from frappe.core.doctype.user_permission.user_permission import get_user_permissions
    permissions = get_user_permissions(get_current_user(user)).get("Warehouse", [])
    direct = {p.doc for p in permissions if not p.applicable_for or p.applicable_for == "Warehouse"}
    if not direct:
        return []
    descendants = set(direct)
    to_visit = list(direct)
    while to_visit:
        curr = to_visit.pop(0)
        children = frappe.get_all(
            "Warehouse",
            filters={"parent_warehouse": curr},
            fields=["name", "is_group"],
        )
        for ch in children:
            if ch.name not in descendants:
                descendants.add(ch.name)
                if ch.is_group:
                    to_visit.append(ch.name)
    return sorted(descendants)


def assigned_warehouse_territories(user=None):
    """Return all Territory names (including descendants) allocated to the user's warehouse(s),
    excluding any child territories explicitly allocated to a different active warehouse."""
    user = get_current_user(user)
    if not frappe.db.exists("DocType", "Warehouse Location Allocation"):
        return []

    whs = set(assigned_warehouses(user))
    all_allocs = frappe.get_all(
        "Warehouse Location Allocation",
        filters={"status": "Active"},
        fields=["name", "warehouse", "warehouse_manager"],
    )
    if not all_allocs:
        return []

    user_alloc_names = [
        a.name for a in all_allocs if a.warehouse_manager == user or (a.warehouse and a.warehouse in whs)
    ]
    if not user_alloc_names:
        return []

    other_alloc_names = [a.name for a in all_allocs if a.name not in set(user_alloc_names)]

    user_direct = frappe.get_all(
        "Warehouse Territory Link",
        filters={"parent": ["in", user_alloc_names]},
        pluck="territory",
    )
    if not user_direct:
        return []

    other_direct = (
        frappe.get_all(
            "Warehouse Territory Link",
            filters={"parent": ["in", other_alloc_names]},
            pluck="territory",
        )
        if other_alloc_names
        else []
    )

    def _bounds(territory_name):
        return frappe.db.get_value("Territory", territory_name, ["lft", "rgt"], as_dict=True)

    def _descendants(bounds):
        return set(
            frappe.get_all(
                "Territory",
                filters={"lft": [">=", bounds.lft], "rgt": ["<=", bounds.rgt]},
                pluck="name",
            )
        )

    user_bounds = [(t, _bounds(t)) for t in user_direct]
    other_bounds = [(ot, _bounds(ot)) for ot in other_direct]

    result = set()
    for t, tb in user_bounds:
        if not tb:
            result.add(t)
            continue
        expanded = _descendants(tb)
        # Exclude any territory (and its descendants) explicitly allocated to another warehouse
        # that is a strict descendant of `t` (most-specific-territory-wins).
        for ot, ob in other_bounds:
            if ob and tb.lft < ob.lft and ob.rgt <= tb.rgt:
                expanded -= _descendants(ob)
        result.update(expanded)

    return sorted(result)


def set_pick_list_territory_warehouse(doc, method=None):
    """Default Pick List warehouse from the Sales Order's allocated territory warehouse."""
    if getattr(doc, "parent_warehouse", None):
        return
    so_names = {
        loc.sales_order for loc in (doc.get("locations") or []) if getattr(loc, "sales_order", None)
    }
    if not so_names:
        return
    so_name = next(iter(so_names))
    so_territory = frappe.db.get_value("Sales Order", so_name, "territory")
    if not so_territory:
        customer = frappe.db.get_value("Sales Order", so_name, "customer")
        if customer:
            so_territory = frappe.db.get_value("Customer", customer, "territory")
    wh = get_warehouse_for_territory(so_territory)
    if wh:
        doc.parent_warehouse = wh


def get_warehouse_for_territory(territory):
    """Return the active allocated primary warehouse for a territory (walking up parent territories)."""
    if not territory or not frappe.db.exists("DocType", "Warehouse Location Allocation"):
        return None
    curr = territory
    visited = set()
    while curr and curr not in visited:
        visited.add(curr)
        row = frappe.db.sql(
            """
            SELECT wla.warehouse
            FROM `tabWarehouse Territory Link` wtl
            JOIN `tabWarehouse Location Allocation` wla ON wla.name = wtl.parent
            WHERE wtl.territory = %s AND wla.status = 'Active'
            LIMIT 1
            """,
            (curr,),
            as_dict=True,
        )
        if row:
            return row[0].warehouse
        curr = frappe.db.get_value("Territory", curr, "parent_territory")
    return None


def warehouse_has_permission(doc, ptype="read", user=None, **kwargs):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    allowed = assigned_warehouses(user)
    doc_name = doc if isinstance(doc, str) else getattr(doc, "name", None)
    return doc_name in allowed if allowed else False


def pick_list_has_permission(doc, ptype="read", user=None, **kwargs):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    doc_obj = frappe.get_doc("Pick List", doc) if isinstance(doc, str) else doc
    allowed = assigned_warehouses(user)
    if not allowed:
        return False
    parent_wh = doc_obj.get("parent_warehouse") if isinstance(doc_obj, dict) else getattr(doc_obj, "parent_warehouse", None)
    if parent_wh and parent_wh not in allowed:
        return False
    locations = doc_obj.get("locations") if isinstance(doc_obj, dict) else getattr(doc_obj, "locations", [])
    for item in (locations or []):
        wh = item.get("warehouse") if isinstance(item, dict) else getattr(item, "warehouse", None)
        if wh and wh not in allowed:
            return False
    return True


def delivery_note_has_permission(doc, ptype="read", user=None, **kwargs):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    doc_obj = frappe.get_doc("Delivery Note", doc) if isinstance(doc, str) else doc
    allowed = assigned_warehouses(user)
    if not allowed:
        return False
    items = doc_obj.get("items") if isinstance(doc_obj, dict) else getattr(doc_obj, "items", [])
    for item in (items or []):
        wh = item.get("warehouse") if isinstance(item, dict) else getattr(item, "warehouse", None)
        if wh and wh not in allowed:
            return False
    return True


def serial_batch_bundle_has_permission(doc, user=None, ptype=None, **kwargs):
    """Allow bundle mutation only inside the authorized Pick List submit service or for warehouse admin."""
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if ptype in {"create", "write", "submit", "cancel", "delete"}:
        pick_list = frappe.flags.get("clothing_pick_bundle")
        doc_obj = frappe.get_doc("Serial and Batch Bundle", doc) if isinstance(doc, str) else doc
        return bool(
            pick_list
            and is_warehouse_manager(user)
            and doc_obj
            and doc_obj.get("voucher_type") == "Pick List"
            and doc_obj.get("voucher_no") == pick_list
        )
    return is_warehouse_manager(user)


def get_warehouse_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return f"`tabWarehouse`.`name` IN ({escaped})"


def get_pick_list_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return (
        f"EXISTS (SELECT 1 FROM `tabPick List Item` pli "
        f"WHERE pli.parent = `tabPick List`.name AND pli.warehouse IN ({escaped}))"
    )


def get_delivery_note_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return (
        f"EXISTS (SELECT 1 FROM `tabDelivery Note Item` dni "
        f"WHERE dni.parent = `tabDelivery Note`.name AND dni.warehouse IN ({escaped}))"
    )


def purchase_receipt_has_permission(doc, ptype="read", user=None, **kwargs):
    """Restrict Purchase Receipt access for Warehouse Managers to their assigned target warehouse(s)."""
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    allowed = assigned_warehouses(user)
    if not allowed:
        return False
    if doc is None:
        return True
    doc_obj = frappe.get_doc("Purchase Receipt", doc) if isinstance(doc, str) else doc
    set_wh = doc_obj.get("set_warehouse") if isinstance(doc_obj, dict) else getattr(doc_obj, "set_warehouse", None)
    if set_wh and set_wh not in allowed:
        return False
    items = doc_obj.get("items") if isinstance(doc_obj, dict) else getattr(doc_obj, "items", [])
    for item in (items or []):
        wh = item.get("warehouse") if isinstance(item, dict) else getattr(item, "warehouse", None)
        if wh and wh not in allowed:
            return False
    if ptype != "create" and not set_wh:
        item_whs = [
            (item.get("warehouse") if isinstance(item, dict) else getattr(item, "warehouse", None))
            for item in (items or [])
        ]
        if not any(wh in allowed for wh in item_whs if wh):
            return False
    return True


def get_purchase_receipt_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return (
        f"(`tabPurchase Receipt`.set_warehouse IN ({escaped}) "
        f"OR EXISTS (SELECT 1 FROM `tabPurchase Receipt Item` pri "
        f"WHERE pri.parent = `tabPurchase Receipt`.name AND pri.warehouse IN ({escaped})))"
    )


def purchase_order_has_permission(doc, ptype="read", user=None, **kwargs):
    """Allow Warehouse Managers read-only access to Purchase Orders for their assigned target warehouse(s)."""
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    if ptype not in ("read", "select"):
        return False
    allowed = assigned_warehouses(user)
    if not allowed:
        return False
    if doc is None:
        return True
    doc_obj = frappe.get_doc("Purchase Order", doc) if isinstance(doc, str) else doc
    set_wh = doc_obj.get("set_warehouse") if isinstance(doc_obj, dict) else getattr(doc_obj, "set_warehouse", None)
    if set_wh and set_wh in allowed:
        return True
    items = doc_obj.get("items") if isinstance(doc_obj, dict) else getattr(doc_obj, "items", [])
    return any(
        (item.get("warehouse") if isinstance(item, dict) else getattr(item, "warehouse", None)) in allowed
        for item in (items or [])
    )


def get_purchase_order_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return (
        f"(`tabPurchase Order`.set_warehouse IN ({escaped}) "
        f"OR EXISTS (SELECT 1 FROM `tabPurchase Order Item` poi "
        f"WHERE poi.parent = `tabPurchase Order`.name AND poi.warehouse IN ({escaped})))"
    )


def delivery_handoff_has_permission(doc, ptype="read", user=None, **kwargs):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return True
    if not is_warehouse_manager(user):
        return False
    doc_obj = frappe.get_doc("Delivery Handoff", doc) if isinstance(doc, str) else doc
    dn_name = getattr(doc_obj, "delivery_note", None)
    if not dn_name:
        return True
    return delivery_note_has_permission(dn_name, ptype=ptype, user=user)


def get_delivery_handoff_conditions(user=None):
    user = get_current_user(user)
    if is_warehouse_admin(user):
        return ""
    if not is_warehouse_manager(user):
        return "1=0"


_WAREHOUSE_RESTRICTED_ITEM_FIELDS = (
    "valuation_rate",
    "standard_rate",
    "opening_stock",
    "is_fixed_asset",
    "asset_category",
    "asset_naming_series",
    "over_delivery_receipt_allowance",
    "over_billing_allowance",
    "max_discount",
    "grant_commission",
    "default_bom",
)
_WAREHOUSE_RESTRICTED_ITEM_TABLES = (
    "item_defaults",
    "supplier_items",
    "customer_items",
    "taxes",
)


def validate_warehouse_item_fields(doc, method=None):
    """Block Clothing Warehouse Manager from setting financial, pricing, or accounting fields on Item."""
    user = get_current_user()
    if is_warehouse_admin(user) or not is_warehouse_manager(user):
        return

    before = doc.get_doc_before_save() if not doc.is_new() else None
    for fieldname in _WAREHOUSE_RESTRICTED_ITEM_FIELDS:
        val = doc.get(fieldname)
        if before is None:
            if val not in (None, "", 0, 0.0):
                frappe.throw(
                    _("Warehouse Managers are not permitted to set {0} on Item.").format(fieldname),
                    frappe.PermissionError,
                )
        elif val != before.get(fieldname):
            frappe.throw(
                _("Warehouse Managers are not permitted to modify {0} on Item.").format(fieldname),
                frappe.PermissionError,
            )

    for table_field in _WAREHOUSE_RESTRICTED_ITEM_TABLES:
        rows = doc.get(table_field) or []
        if before is None:
            if rows:
                frappe.throw(
                    _("Warehouse Managers are not permitted to set {0} on Item.").format(table_field),
                    frappe.PermissionError,
                )
        else:
            prev_rows = [r.as_dict() for r in (before.get(table_field) or [])]
            curr_rows = [r.as_dict() for r in rows]
            if len(curr_rows) != len(prev_rows):
                frappe.throw(
                    _("Warehouse Managers are not permitted to modify {0} on Item.").format(table_field),
                    frappe.PermissionError,
                )
    allowed = assigned_warehouses(user)
    if not allowed:
        return "1=0"
    escaped = ", ".join(frappe.db.escape(wh) for wh in allowed)
    return (
        f"EXISTS (SELECT 1 FROM `tabDelivery Note Item` dni "
        f"WHERE dni.parent = `tabDelivery Handoff`.delivery_note AND dni.warehouse IN ({escaped}))"
    )
