function _strip_purchase_list_columns(listview) {
    const is_admin =
        frappe.user.has_role("System Manager") ||
        frappe.user.has_role("Clothing Business Administrator");
    if (is_admin) return;
    const hidden = new Set(["grand_total", "base_grand_total", "per_billed", "billing_status", "total", "net_total"]);
    if (Array.isArray(listview.columns)) {
        listview.columns = listview.columns.filter((col) => {
            const fn = col && col.df && col.df.fieldname;
            return !hidden.has(fn);
        });
    }
}

frappe.listview_settings["Purchase Order"] = {
    onload: _strip_purchase_list_columns,
    refresh: _strip_purchase_list_columns,
};

frappe.listview_settings["Purchase Receipt"] = {
    onload: _strip_purchase_list_columns,
    refresh: _strip_purchase_list_columns,
};
