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
    brand(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_category(frm) {
        _refresh_clothing_metadata_options(frm);
        _update_auto_item_name(frm);
    },
    custom_clothing_product_type(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_fit(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_pattern(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_style_code(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_collection(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_fabric(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_season(frm) {
        _update_auto_item_name(frm);
    },
});

function _update_auto_item_name(frm) {
    if (frm.doc.variant_of) return;
    frappe.call({
        method: "clothing_metadata.taxonomy.preview_item_name",
        args: { doc: frm.doc },
        callback(r) {
            if (r.message) {
                frm.set_value("item_name", r.message);
            }
        },
    });
}

function _refresh_clothing_metadata_options(frm) {
    const category = frm.doc.custom_clothing_category || "";
    frappe.call({
        method: "clothing_metadata.taxonomy.get_dynamic_metadata_field_map",
        callback(mapRes) {
            const fieldMap = mapRes.message || {};
            frappe.call({
                method: "clothing_metadata.taxonomy.get_clothing_metadata_options",
                args: { category },
                callback(r) {
                    const opts = r.message || {};
                    for (const [key, fieldname] of Object.entries(fieldMap)) {
                        if (!frm.fields_dict[fieldname]) continue;
                        const values = opts[key] || [];
                        frm.set_df_property(fieldname, "options", ["", ...values].join("\n"));
                    }
                },
            });
        },
    });
}
