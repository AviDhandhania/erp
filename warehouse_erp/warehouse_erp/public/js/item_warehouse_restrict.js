frappe.ui.form.on("Item", {
    refresh(frm) {
        const is_privileged =
            frappe.session.user === "Administrator" ||
            frappe.user.has_role("System Manager") ||
            frappe.user.has_role("Clothing Business Administrator");
        if (is_privileged || !frappe.user.has_role("Clothing Warehouse Manager")) {
            return;
        }

        const restricted_fields = [
            "valuation_rate",
            "standard_rate",
            "opening_stock",
            "is_fixed_asset",
            "asset_category",
            "asset_naming_series",
            "item_defaults",
            "over_delivery_receipt_allowance",
            "over_billing_allowance",
            "is_purchase_item",
            "purchase_uom",
            "min_order_qty",
            "safety_stock",
            "lead_time_days",
            "supplier_items",
            "is_sales_item",
            "sales_uom",
            "max_discount",
            "customer_items",
            "grant_commission",
            "taxes",
            "include_item_in_manufacturing",
            "default_bom",
            "inspection_required_before_purchase",
            "inspection_required_before_delivery",
            "quality_inspection_template",
            "purchasing_tab",
            "sales_tab",
            "accounting_tab",
            "manufacturing_tab",
            "quality_tab",
            "tax_tab",
        ];

        restricted_fields.forEach((f) => {
            if (frm.fields_dict[f]) {
                frm.set_df_property(f, "hidden", 1);
            }
        });
    },
});
