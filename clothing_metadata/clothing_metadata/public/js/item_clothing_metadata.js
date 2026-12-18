frappe.ui.form.on("Item", {
    refresh(frm) {
        _refresh_clothing_metadata_options(frm);
        if (
            frappe.user.has_role("System Manager") ||
            frappe.user.has_role("Clothing Business Administrator")
        ) {
            frm.add_custom_button(
                __("Clothing Metadata Settings"),
                () => frappe.set_route("Form", "Clothing Metadata Settings"),
                __("Clothing Metadata")
            );
        }
    },
    custom_clothing_category(frm) {
        _refresh_clothing_metadata_options(frm);
    },
});

function _refresh_clothing_metadata_options(frm) {
    const category = frm.doc.custom_clothing_category || "";
    frappe.call({
        method: "clothing_metadata.taxonomy.get_clothing_metadata_options",
        args: { category },
        callback(r) {
            const opts = r.message || {};
            const map = {
                "Category": "custom_clothing_category",
                "Product Type": "custom_clothing_product_type",
                "Size": "custom_clothing_size",
                "Fit": "custom_clothing_fit",
                "Pattern": "custom_clothing_pattern",
            };
            for (const [key, fieldname] of Object.entries(map)) {
                if (!frm.fields_dict[fieldname]) continue;
                const values = opts[key] || [];
                frm.set_df_property(fieldname, "options", ["", ...values].join("\n"));
            }
        },
    });
}
