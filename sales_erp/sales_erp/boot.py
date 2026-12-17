"""Keep Sales ERP operational users inside their purpose-built application."""

import frappe
from sales_erp.insights_compat import is_insights_admin
from sales_erp.roles import ALL_ROLES, ROLE_ASM, ROLE_BUSINESS_ADMIN, ROLE_RSM
from sales_erp.security import get_current_user, get_user_roles

APP_MODULE_MAP = {
    "sales_erp": "Sales ERP",
    "warehouse_erp": "Warehouse ERP",
    "quality_erp": "Quality ERP",
}


def get_user_operational_permitted_apps(user=None):
    user = user or frappe.session.user
    if not user or user in ("Administrator", "Guest"):
        return None
    roles = set(frappe.get_roles(user))
    if "System Manager" in roles or ROLE_BUSINESS_ADMIN in roles:
        return None

    sales_roles = {"Clothing Area Sales Manager", "Clothing Regional Sales Manager"}
    wh_roles = {"Clothing Warehouse Manager"}
    quality_roles = {"Clothing Quality Inspector", "Clothing Quality Manager"}

    permitted = set()
    if roles & sales_roles:
        permitted.add("sales_erp")
    if roles & wh_roles:
        permitted.add("warehouse_erp")
    if roles & quality_roles:
        permitted.add("quality_erp")

    return permitted if permitted else None


def ensure_module_app_mapped():
    """Ensure sales_erp, warehouse_erp, and quality_erp are always mapped in local.module_app."""
    module_app = getattr(frappe.local, "module_app", None)
    if module_app is None:
        frappe.setup_module_map()
        module_app = getattr(frappe.local, "module_app", None) or {}

    for key, app in [
        ("sales_erp", "sales_erp"),
        ("Sales ERP", "sales_erp"),
        ("sales-erp", "sales_erp"),
        ("warehouse_erp", "warehouse_erp"),
        ("Warehouse ERP", "warehouse_erp"),
        ("warehouse-erp", "warehouse_erp"),
        ("quality_erp", "quality_erp"),
        ("Quality ERP", "quality_erp"),
        ("quality-erp", "quality_erp"),
    ]:
        module_app[key] = app
    frappe.local.module_app = module_app


def apply_runtime_patches():
    """Patch get_apps, check_app_permission, and get_workspaces to guarantee strict operational app isolation."""
    ensure_module_app_mapped()

    # 1. Patch erpnext.check_app_permission to hide ERPNext from operational users
    try:
        import functools
        import erpnext
        if not getattr(erpnext, "_isolation_patched", False):
            orig_check = erpnext.check_app_permission

            @functools.wraps(orig_check)
            def filtered_check_app_permission(*args, **kwargs):
                perm = get_user_operational_permitted_apps()
                if perm is not None:
                    return False
                return orig_check(*args, **kwargs)

            filtered_check_app_permission._original = orig_check
            erpnext.check_app_permission = filtered_check_app_permission
            erpnext._isolation_patched = True
    except Exception:
        pass

    # 2. Patch frappe.apps.get_apps to only return permitted operational apps
    try:
        import functools
        import frappe.apps
        if not getattr(frappe.apps, "_isolation_patched", False):
            orig_get_apps = frappe.apps.get_apps

            @frappe.whitelist(allow_guest=True)
            @functools.wraps(orig_get_apps)
            def filtered_get_apps(*args, **kwargs):
                apps = orig_get_apps(*args, **kwargs)
                perm = get_user_operational_permitted_apps()
                if perm is not None:
                    return [a for a in apps if a.get("name") in perm]
                return apps

            filtered_get_apps._original = orig_get_apps
            frappe.apps.get_apps = filtered_get_apps
            if hasattr(frappe, "whitelisted"):
                frappe.whitelisted.add(filtered_get_apps)
            if hasattr(frappe, "guest_methods"):
                frappe.guest_methods.add(filtered_get_apps)
            if hasattr(frappe, "xss_safe_methods"):
                frappe.xss_safe_methods.add(filtered_get_apps)
            frappe.apps._isolation_patched = True
    except Exception:
        pass

    # 3. Patch frappe.desk.desktop.get_workspaces to only return permitted workspaces
    try:
        import functools
        import frappe.desk.desktop
        if not getattr(frappe.desk.desktop, "_isolation_patched", False):
            orig_get_workspaces = frappe.desk.desktop.get_workspaces

            @functools.wraps(orig_get_workspaces)
            def filtered_get_workspaces(*args, **kwargs):
                res = orig_get_workspaces(*args, **kwargs)
                perm = get_user_operational_permitted_apps()
                if perm is not None and isinstance(res, dict) and "pages" in res:
                    perm_modules = {APP_MODULE_MAP[app] for app in perm if app in APP_MODULE_MAP}
                    res["pages"] = [
                        p for p in res["pages"]
                        if p.get("app") in perm or p.get("module") in perm_modules or p.get("name") in perm_modules
                    ]
                return res

            filtered_get_workspaces._original = orig_get_workspaces
            frappe.desk.desktop.get_workspaces = filtered_get_workspaces
            if hasattr(frappe, "whitelisted") and orig_get_workspaces in frappe.whitelisted:
                frappe.whitelisted.add(filtered_get_workspaces)
            frappe.desk.desktop._isolation_patched = True
    except Exception:
        pass

    # 4. Patch frappe.desk.desktop.get_desktop_page to filter Sales ERP workspace cards/shortcuts by role
    try:
        import functools
        import frappe.desk.desktop
        if not getattr(frappe.desk.desktop, "_sales_page_patched", False):
            orig_get_desktop_page = frappe.desk.desktop.get_desktop_page

            @frappe.whitelist()
            @functools.wraps(orig_get_desktop_page)
            def filtered_get_desktop_page(page):
                res = orig_get_desktop_page(page)
                user = get_current_user()
                roles = get_user_roles(user)
                is_admin = user == "Administrator" or "System Manager" in roles or ROLE_BUSINESS_ADMIN in roles
                if is_admin or not isinstance(res, dict):
                    return res

                is_rsm = ROLE_RSM in roles
                is_asm = ROLE_ASM in roles and not is_rsm
                if not (is_rsm or is_asm):
                    return res

                blocked = set(_ADMIN_ONLY_SIDEBAR_TARGETS)
                if is_asm:
                    blocked |= _RSM_ONLY_SIDEBAR_TARGETS | {"Retailer Visit Report", "Retailer Cadence and Exposure Report"}

                if "shortcuts" in res and isinstance(res["shortcuts"], dict):
                    res["shortcuts"]["items"] = [
                        s for s in res["shortcuts"].get("items") or []
                        if s.get("link_to") not in blocked
                    ]
                if "cards" in res and isinstance(res["cards"], dict):
                    for card in res["cards"].get("items") or []:
                        if isinstance(card, dict) and "links" in card:
                            card["links"] = [
                                l for l in card.get("links") or []
                                if l.get("link_to") not in blocked
                            ]
                return res

            filtered_get_desktop_page._original = orig_get_desktop_page
            frappe.desk.desktop.get_desktop_page = filtered_get_desktop_page
            if hasattr(frappe, "whitelisted"):
                frappe.whitelisted.add(filtered_get_desktop_page)
            frappe.desk.desktop._sales_page_patched = True
    except Exception:
        pass


_ADMIN_ONLY_SIDEBAR_TARGETS = {
    "Item",
    "Price List",
    "ASM Supervision",
    "Territory",
    "Customer Group",
    "Clothing Sales Settings",
}

_RSM_ONLY_SIDEBAR_TARGETS = {
    "Customer",
    "Retailer Credit Limit Request",
    "RSM Visit Obligation",
    "retailer-assignments",
    "Retailer Assignment History",
}


def _filter_sales_sidebar_items(items, roles):
    """Filter Sales ERP sidebar items by operational role (ASM vs RSM)."""
    is_rsm = ROLE_RSM in roles
    blocked = set(_ADMIN_ONLY_SIDEBAR_TARGETS)
    if not is_rsm:
        blocked |= _RSM_ONLY_SIDEBAR_TARGETS

    filtered = []
    for item in items or []:
        if item.get("type") == "Section Break" and item.get("label") == "Administration & Setup":
            continue
        if item.get("link_to") in blocked:
            continue
        filtered.append(item)
    return filtered


def restrict_sales_app_visibility(bootinfo):
    """Enforce app visibility scoping:
    1. Frappe Insights is strictly available only to admins.
    2. Operational sales users (ASM, RSM) can ONLY see Sales ERP.
       All other applications (ERPNext, India Compliance, Warehouse ERP, Quality ERP, etc.)
       are hidden.
    """
    apply_runtime_patches()
    if bootinfo.get("module_app"):
        bootinfo["module_app"]["sales_erp"] = "sales_erp"
        bootinfo["module_app"]["warehouse_erp"] = "warehouse_erp"
        bootinfo["module_app"]["quality_erp"] = "quality_erp"
        bootinfo["module_app"]["Sales ERP"] = "sales_erp"
        bootinfo["module_app"]["Warehouse ERP"] = "warehouse_erp"
        bootinfo["module_app"]["Quality ERP"] = "quality_erp"
        bootinfo["module_app"]["sales-erp"] = "sales_erp"
        bootinfo["module_app"]["warehouse-erp"] = "warehouse_erp"
        bootinfo["module_app"]["quality-erp"] = "quality_erp"
    user = get_current_user()
    roles = get_user_roles(user)
    sales_roles = {row["role_name"] for row in ALL_ROLES if row["role_name"] != ROLE_BUSINESS_ADMIN}
    is_sales_user = bool(roles & sales_roles)
    is_admin = user == "Administrator" or "System Manager" in roles or ROLE_BUSINESS_ADMIN in roles

    # 1. Enforce admin-only for Insights: non-admins must never see Insights tile
    if not is_insights_admin(user, roles=roles):
        for app in bootinfo.get("app_data") or []:
            if app.get("app_name") in ("insights", "insights_v2"):
                app.update(
                    on_apps_screen=False,
                    app_route="",
                    desk_route="",
                    dock=[],
                )

    # 2. Operational sales users should only see Sales ERP.
    if is_sales_user and not is_admin:
        for app in bootinfo.get("app_data") or []:
            if app.get("app_name") != "sales_erp":
                app.update(
                    on_apps_screen=False,
                    app_route="",
                    desk_route="",
                    dock=[],
                )
            else:
                app["on_apps_screen"] = True
                app["desk_route"] = "/desk/sales-erp"
                app["app_route"] = "/desk/sales-erp"

        if "apps_data" in bootinfo and isinstance(bootinfo["apps_data"], dict):
            apps_list = bootinfo["apps_data"].get("apps") or []
            bootinfo["apps_data"]["apps"] = [a for a in apps_list if a.get("name") == "sales_erp"]
            bootinfo["apps_data"]["default_path"] = "/desk/sales-erp"

        if bootinfo.get("module_sidebars"):
            bootinfo["module_sidebars"] = {
                m: v for m, v in bootinfo["module_sidebars"].items() if v.get("app") == "sales_erp" or m == "Sales ERP"
            }
            if "Sales ERP" in bootinfo["module_sidebars"]:
                s_sidebar = bootinfo["module_sidebars"]["Sales ERP"]
                if not s_sidebar.get("workspaces"):
                    s_sidebar["workspaces"] = ["Sales ERP"]
                s_sidebar["items"] = _filter_sales_sidebar_items(s_sidebar.get("items"), roles)

        bootinfo["home_shell"] = "Sales ERP"
        bootinfo["home_page"] = "desktop"
        bootinfo["is_operational_user"] = True
        bootinfo["operational_home_route"] = "sales-erp"

        if bootinfo.get("workspaces") and isinstance(bootinfo["workspaces"], dict):
            bootinfo["workspaces"]["pages"] = [
                w for w in bootinfo["workspaces"].get("pages") or []
                if w.get("module") == "Sales ERP" or w.get("app") == "sales_erp" or w.get("name") == "Sales ERP"
            ]
            bootinfo["allowed_workspaces"] = bootinfo["workspaces"]["pages"]

        if bootinfo.get("dock") and isinstance(bootinfo["dock"], dict):
            bootinfo["dock"] = {k: v for k, v in bootinfo["dock"].items() if k == "sales_erp"}
    elif not is_admin:
        for app in bootinfo.get("app_data") or []:
            if app.get("app_name") == "sales_erp":
                app["on_apps_screen"] = False
