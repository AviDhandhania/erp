"""Server authorization and assignment restrictions, alongside native permissions."""
import frappe
from frappe.utils import getdate, nowdate
from sales_erp.roles import (
    ALL_ROLES, ROLE_BUSINESS_ADMIN, ROLE_SALESPERSON, ROLE_SALES_MANAGER,
    ROLE_WAREHOUSE_MANAGER, SUPER_USER_ROLES,
)
ClothingPermissionError = frappe.PermissionError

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

def is_clothing_admin(user=None):
    return has_any_role({ROLE_BUSINESS_ADMIN}, user)

def is_sales_manager(user=None):
    return has_any_role({ROLE_BUSINESS_ADMIN, ROLE_SALES_MANAGER}, user)

def is_warehouse_manager(user=None):
    return has_any_role({ROLE_BUSINESS_ADMIN, ROLE_WAREHOUSE_MANAGER}, user)

def is_salesperson(user=None):
    return has_any_role({ROLE_SALESPERSON, ROLE_SALES_MANAGER, ROLE_BUSINESS_ADMIN}, user)

def is_warehouse_operator(user=None):
    return has_any_role({ROLE_WAREHOUSE_MANAGER, ROLE_BUSINESS_ADMIN}, user)

def has_app_access():
    return has_any_role({r["role_name"] for r in ALL_ROLES})

has_sales_app_access = has_app_access

def get_active_operational_role(user=None):
    for check, label in ((is_clothing_admin, "Administrator"), (is_sales_manager, "Regional Sales Manager"),
                         (is_warehouse_manager, "Warehouse Manager"), (is_salesperson, "Area Sales Manager"),
                         (is_warehouse_operator, "Warehouse Operator")):
        if check(user):
            return label
    return "Standard User"

def assigned_documents(doctype, user=None, applicable_for=None):
    """Native User Permissions include permitted warehouse descendants."""
    from frappe.core.doctype.user_permission.user_permission import get_user_permissions
    permissions = get_user_permissions(get_current_user(user)).get(doctype, [])
    return sorted({p.doc for p in permissions if not p.applicable_for or p.applicable_for == (applicable_for or doctype)})


def assigned_sales_territories(user=None):
    """Return active assignment Territories; User Permissions are only the native mirror."""
    current = get_current_user(user)
    roles = get_user_roles(current)
    if ROLE_SALESPERSON in roles:
        fieldname = "asm"
    elif ROLE_SALES_MANAGER in roles:
        fieldname = "rsm"
    else:
        return []
    today = getdate(nowdate())
    rows = frappe.db.sql(
        f"""
        SELECT DISTINCT territory
        FROM `tabASM Supervision`
        WHERE `{fieldname}` = %s
          AND status = 'Active'
          AND effective_from <= %s
          AND (effective_to IS NULL OR effective_to >= %s)
          AND territory IS NOT NULL
        """,
        (current, today, today),
        as_dict=True,
    )
    return sorted(row.territory for row in rows)

def has_retailer_access(customer_name, user=None):
    if is_clothing_admin(user):
        return True
    roles = get_user_roles(user)
    if roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}:
        territories = assigned_sales_territories(user)
        return bool(
            territories
            and frappe.db.get_value("Customer", customer_name, "territory")
            in territories
        )
    return False

def has_warehouse_access(warehouse_name, user=None):
    return is_warehouse_manager(user) or (is_warehouse_operator(user) and warehouse_name in assigned_documents("Warehouse", user))

def customer_has_permission(doc, user=None, ptype=None, **kwargs):
    user = get_current_user(user)
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return True
    if not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}):
        return True
    name = doc if isinstance(doc, str) else getattr(doc, "name", None)
    return has_retailer_access(name, user) if name else True

def warehouse_has_permission(doc, user=None, ptype=None, **kwargs):
    return is_warehouse_manager(user)

def _assignment_conditions(doctype, role, manager_check, user):
    if manager_check(user):
        return ""
    return "1=0"

def get_salesperson_customer_conditions(user=None):
    user = get_current_user(user)
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return ""
    if not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}):
        return ""
    territories = assigned_sales_territories(user)
    if not territories:
        return "1=0"
    allowed = ", ".join(frappe.db.escape(name) for name in territories)
    return f"`tabCustomer`.`territory` in ({allowed})"

def get_operator_warehouse_conditions(user=None):
    return "" if is_warehouse_manager(user) else "1=0"


def _sales_document_conditions(doctype, user=None):
    user = get_current_user(user)
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return ""
    if not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}):
        return ""
    territories = assigned_sales_territories(user)
    if not territories:
        return "1=0"
    allowed = ", ".join(frappe.db.escape(name) for name in territories)
    return (
        f"`tab{doctype}`.`customer` in "
        f"(select name from `tabCustomer` where territory in ({allowed}))"
    )


def _warehouse_document_conditions(doctype, user=None):
    return "" if is_warehouse_manager(user) else "1=0"
    child, field = ("Pick List Item", "locations") if doctype == "Pick List" else ("Delivery Note Item", "items")
    relation = f"clothing_line.parent = `tab{doctype}`.name AND clothing_line.parenttype = {frappe.db.escape(doctype)} AND clothing_line.parentfield = {frappe.db.escape(field)}"
    # Reject mixed-warehouse documents as well as documents without a warehouse.
    conditions = f"EXISTS (SELECT 1 FROM `tab{child}` clothing_line WHERE {relation}) AND NOT EXISTS (SELECT 1 FROM `tab{child}` clothing_line WHERE {relation} AND (clothing_line.warehouse IS NULL OR clothing_line.warehouse NOT IN ({allowed})))"
    if doctype == "Pick List":
        conditions += f" AND EXISTS (SELECT 1 FROM `tabToDo` task WHERE task.reference_type = 'Pick List' AND task.reference_name = `tabPick List`.name AND task.allocated_to = {frappe.db.escape(get_current_user(user))} AND task.status = 'Open')"
    return conditions


def sales_order_conditions(user=None):
    user = get_current_user(user)
    roles = get_user_roles(user)
    if not is_clothing_admin(user) and "System Manager" not in roles and not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}) and ROLE_WAREHOUSE_MANAGER in roles:
        base = "`tabSales Order`.`docstatus` = 1 AND `tabSales Order`.`status` IN ('To Deliver and Bill', 'To Deliver')"
        try:
            from warehouse_erp.security import assigned_warehouse_territories
            territories = assigned_warehouse_territories(user)
        except ImportError:
            return base
        if not territories:
            return "1=0"
        escaped = ", ".join(frappe.db.escape(t) for t in territories)
        return (
            f"({base}) AND ("
            f"`tabSales Order`.`territory` IN ({escaped}) "
            f"OR EXISTS (SELECT 1 FROM `tabCustomer` c WHERE c.name = `tabSales Order`.customer AND c.territory IN ({escaped}))"
            f")"
        )
    return _sales_document_conditions("Sales Order", user)


def delivery_note_conditions(user=None):
    return " AND ".join(f"({c})" for c in (_sales_document_conditions("Delivery Note", user), _warehouse_document_conditions("Delivery Note", user)) if c)


def pick_list_conditions(user=None):
    return _warehouse_document_conditions("Pick List", user)


def retailer_application_conditions(user=None):
    if is_clothing_admin(user):
        return ""
    roles = get_user_roles(user)
    if ROLE_SALES_MANAGER in roles:
        territories = assigned_sales_territories(user)
        if not territories:
            return "1=0"
        allowed = ", ".join(frappe.db.escape(name) for name in territories)
        return f"`tabRetailer Application`.`territory` in ({allowed})"
    if ROLE_SALESPERSON in roles:
        return f"`tabRetailer Application`.`owner` = {frappe.db.escape(get_current_user(user))}"
    return "1=0"


def retailer_visit_conditions(user=None):
    if is_clothing_admin(user):
        return ""
    roles = get_user_roles(user)
    if ROLE_SALES_MANAGER in roles:
        territories = assigned_sales_territories(user)
        if not territories:
            return "1=0"
        allowed = ", ".join(frappe.db.escape(name) for name in territories)
        return (
            "`tabRetailer Visit`.`customer` in "
            f"(select name from `tabCustomer` where territory in ({allowed}))"
        )
    if ROLE_SALESPERSON in roles:
        return f"`tabRetailer Visit`.`salesperson` = {frappe.db.escape(get_current_user(user))}"
    return "1=0"


def retailer_credit_limit_request_conditions(user=None):
    if is_clothing_admin(user):
        return ""
    roles = get_user_roles(user)
    if roles & {ROLE_SALES_MANAGER, ROLE_SALESPERSON}:
        territories = assigned_sales_territories(user)
        if not territories:
            return "1=0"
        allowed = ", ".join(frappe.db.escape(name) for name in territories)
        return (
            "`tabRetailer Credit Limit Request`.`customer` in "
            f"(select name from `tabCustomer` where territory in ({allowed}))"
        )
    return "1=0"


def retailer_credit_limit_request_has_permission(doc, user=None, ptype=None, **kwargs):
    user = get_current_user(user)
    if is_clothing_admin(user):
        return True
    roles = get_user_roles(user)

    if ptype == "create":
        if ROLE_SALES_MANAGER not in roles:
            return False
        customer = getattr(doc, "customer", None)
        return not customer or has_retailer_access(customer, user)

    customer = getattr(doc, "customer", None)
    if not customer or not has_retailer_access(customer, user):
        return False

    if ptype in ("write", "delete"):
        status = getattr(doc, "status", None)
        if status in ("Approved", "Rejected"):
            return False
        if ptype == "write":
            return getattr(doc, "proposer", None) == user
        return False

    return True


def asm_supervision_conditions(user=None):
    if is_clothing_admin(user):
        return ""
    roles = get_user_roles(user)
    current = get_current_user(user)
    if ROLE_SALES_MANAGER in roles:
        return f"`tabASM Supervision`.`rsm` = {frappe.db.escape(current)}"
    if ROLE_SALESPERSON in roles:
        return f"`tabASM Supervision`.`asm` = {frappe.db.escape(current)}"
    return "1=0"


def asm_supervision_has_permission(doc, user=None, ptype=None, **kwargs):
    if is_clothing_admin(user):
        return True
    if ptype in {"create", "write", "delete", "cancel"}:
        return False
    roles = get_user_roles(user)
    current = get_current_user(user)
    if ROLE_SALES_MANAGER in roles:
        return doc.rsm == current
    if ROLE_SALESPERSON in roles:
        return doc.asm == current
    return False


def retailer_assignment_history_conditions(user=None):
    if is_clothing_admin(user):
        return ""
    roles = get_user_roles(user)
    current = get_current_user(user)
    escaped_user = frappe.db.escape(current)
    if ROLE_SALES_MANAGER in roles:
        territories = assigned_sales_territories(user)
        conds = [
            f"`tabRetailer Assignment History`.`new_rsm` = {escaped_user}",
            f"`tabRetailer Assignment History`.`previous_rsm` = {escaped_user}",
        ]
        if territories:
            allowed = ", ".join(frappe.db.escape(t) for t in territories)
            conds.append(f"`tabRetailer Assignment History`.`territory` in ({allowed})")
        return f"({' OR '.join(conds)})"
    return "1=0"


def retailer_assignment_history_has_permission(doc, user=None, ptype=None, **kwargs):
    if is_clothing_admin(user):
        return True
    if ptype in {"create", "write", "delete", "cancel"}:
        return False
    roles = get_user_roles(user)
    current = get_current_user(user)
    if ROLE_SALES_MANAGER in roles:
        if doc.get("new_rsm") == current or doc.get("previous_rsm") == current:
            return True
        if doc.get("territory") and doc.get("territory") in assigned_sales_territories(user):
            return True
    return False
    return False


def retailer_record_has_permission(doc, user=None, ptype=None, **kwargs):
    if is_clothing_admin(user):
        return True
    roles = get_user_roles(user)
    if not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}):
        return False
    if doc.doctype == "Retailer Application":
        if ptype == "create":
            return True
        if ROLE_SALES_MANAGER in roles:
            return doc.territory in assigned_sales_territories(user)
        return doc.owner == get_current_user(user) or doc.salesperson == get_current_user(user)
    # Retailer Visit
    if ptype == "create":
        return not getattr(doc, "customer", None) or has_retailer_access(doc.customer, user)
    if ROLE_SALES_MANAGER in roles:
        return has_retailer_access(doc.customer, user)
    return (
        (doc.salesperson == get_current_user(user) or doc.owner == get_current_user(user))
        and has_retailer_access(doc.customer, user)
    )


def operational_document_has_permission(doc, user=None, ptype=None, **kwargs):
    if not doc:
        return True
    user = get_current_user(user)
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return True
    if isinstance(doc, str):
        return True
    if doc.doctype in ("Sales Order", "Delivery Note") and roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}:
        customer = doc.get("customer")
        if customer and not has_retailer_access(customer, user):
            return False
        if (
            doc.doctype == "Sales Order"
            and doc.get("docstatus") == 1
            and ROLE_SALESPERSON in roles
            and ROLE_SALES_MANAGER not in roles
            and ptype in {"write", "submit", "cancel", "delete"}
        ):
            return False
    if doc.doctype == "Sales Order" and ROLE_WAREHOUSE_MANAGER in roles and not (roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}):
        if doc.get("docstatus") != 1 or doc.get("status") not in ("To Deliver and Bill", "To Deliver"):
            return False
        try:
            from warehouse_erp.security import assigned_warehouse_territories
            territories = set(assigned_warehouse_territories(user))
            so_territory = doc.get("territory") or (
                frappe.db.get_value("Customer", doc.get("customer"), "territory") if doc.get("customer") else None
            )
            if not territories or (so_territory and so_territory not in territories):
                return False
        except ImportError:
            pass
    if doc.doctype in ("Pick List", "Delivery Note") and not is_warehouse_manager(user):
        return False
    return True


def serial_batch_bundle_has_permission(doc, user=None, ptype=None, **kwargs):
    """Allow bundle mutation only inside the authorized Pick List submit service."""
    if ptype in {"create", "write", "submit", "cancel", "delete"}:
        pick_list = frappe.flags.get("clothing_pick_bundle")
        return bool(
            pick_list
            and is_warehouse_manager(user)
            and doc.get("voucher_type") == "Pick List"
            and doc.get("voucher_no") == pick_list
        )
    return True


def user_has_permission(doc, user=None, ptype=None, **kwargs):
    """Keep operational Clothing ERP users out of framework user management."""
    user = get_current_user(user)
    if not user or user == "Administrator":
        return True
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return True
    if roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}:
        return False
    if ROLE_WAREHOUSE_MANAGER in roles and not is_clothing_admin(user):
        return False
    return True


def user_query_conditions(user=None):
    """Restrict operational clothing roles from listing framework user records."""
    user = get_current_user(user)
    if not user or user == "Administrator":
        return ""
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return ""
    if roles & {ROLE_SALESPERSON, ROLE_SALES_MANAGER}:
        return "1=0"
    if ROLE_WAREHOUSE_MANAGER in roles and not is_clothing_admin(user):
        return "1=0"
    return ""


def strip_customer_fields_for_rsm(doc, method=None):
    """Strip non-essential ERPNext Customer fields on the server when loaded by an RSM."""
    user = get_current_user()
    if not user or user == "Administrator":
        return
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles:
        return
    if ROLE_SALES_MANAGER not in roles:
        return

    for table_field in ("accounts", "portal_users", "companies"):
        if doc.get(table_field):
            doc.set(table_field, [])

    for scalar_field in (
        "payment_terms",
        "default_bank_account",
        "default_price_list",
        "tax_id",
        "gstin",
        "pan",
        "is_internal_customer",
        "represents_company",
        "loyalty_program",
        "loyalty_program_tier",
    ):
        if doc.get(scalar_field):
            doc.set(scalar_field, None)


def strip_retailer_application_fields_for_asm(doc, method=None):
    """Strip RSM commercial review fields on the server when Retailer Application is loaded by an ASM."""
    user = get_current_user()
    if not user or user == "Administrator":
        return
    roles = get_user_roles(user)
    if is_clothing_admin(user) or "System Manager" in roles or ROLE_SALES_MANAGER in roles:
        return
    if ROLE_SALESPERSON not in roles:
        return

    for fieldname in (
        "approved_credit_limit",
        "proposed_credit_limit",
        "recommended_credit_limit",
        "commercial_review_notes",
        "rsm_review_notes",
    ):
        if doc.get(fieldname) is not None:
            doc.set(fieldname, None)
