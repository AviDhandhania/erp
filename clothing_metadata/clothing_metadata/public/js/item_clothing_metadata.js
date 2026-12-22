frappe.ui.form.on("Item", {
    refresh(frm) {
        _refresh_clothing_metadata_options(frm);
        _prefill_article_and_item_code(frm);
        _sync_hsn_taxes_table(frm, false);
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
    gst_hsn_code(frm) {
        _sync_hsn_taxes_table(frm, true);
    },
    brand(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_category(frm) {
        _refresh_clothing_metadata_options(frm);
        _update_auto_hsn(frm);
        _update_auto_item_name(frm);
    },
    custom_clothing_product_type(frm) {
        _refresh_clothing_metadata_options(frm);
        _update_auto_hsn(frm);
        _update_auto_item_name(frm);
    },
    custom_clothing_fit(frm) {
        _update_auto_item_name(frm);
    },
    custom_clothing_pattern(frm) {
        _update_auto_item_name(frm);
    },
});

function _prefill_article_and_item_code(frm) {
    if (!frm.is_new() || frm.doc.variant_of) return;
    if (frm.doc.custom_article_number && frm.doc.item_code) return;
    frappe.call({
        method: "clothing_metadata.taxonomy.preview_next_article_number",
        callback(r) {
            const nextCode = r.message;
            if (!nextCode) return;
            if (!frm.doc.custom_article_number) {
                frm.set_value("custom_article_number", nextCode);
            }
            if (!frm.doc.item_code) {
                frm.set_value("item_code", nextCode);
            }
        },
    });
}

function _sync_hsn_taxes_table(frm, forceReload) {
    const hsn = (frm.doc.gst_hsn_code || "").trim();
    if (!hsn) {
        frm.set_df_property("taxes", "description", "");
        return;
    }
    frm.set_df_property(
        "taxes",
        "description",
        __("Note: Taxes shown here are synced with GST HSN Code {0}. Saving changes to this table will update GST taxes for ALL items with HSN {0}.", [hsn])
    );
    if (!forceReload && (frm.doc.taxes || []).length) {
        return;
    }
    frappe.call({
        method: "clothing_metadata.taxonomy.get_hsn_taxes",
        args: { hsn_code: hsn },
        callback(r) {
            const rows = r.message || [];
            frm.clear_table("taxes");
            rows.forEach((row) => {
                frm.add_child("taxes", {
                    item_tax_template: row.item_tax_template,
                    tax_category: row.tax_category || "",
                    valid_from: row.valid_from || "",
                    minimum_net_rate: row.minimum_net_rate || 0,
                    maximum_net_rate: row.maximum_net_rate || 0,
                });
            });
            frm.refresh_field("taxes");
        },
    });
}

function _update_auto_hsn(frm) {
    if (frm.doc.variant_of || frm.doc.gst_hsn_code) return;
    frappe.call({
        method: "clothing_metadata.taxonomy.get_hsn_for_metadata",
        args: {
            category: frm.doc.custom_clothing_category || "",
            product_type: frm.doc.custom_clothing_product_type || "",
        },
        callback(r) {
            if (r.message && !frm.doc.gst_hsn_code) {
                frm.set_value("gst_hsn_code", r.message);
            }
        },
    });
}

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
    const product_type = frm.doc.custom_clothing_product_type || "";
    frappe.call({
        method: "clothing_metadata.taxonomy.get_dynamic_metadata_field_map",
        callback(mapRes) {
            const fieldMap = mapRes.message || {};
            frappe.call({
                method: "clothing_metadata.taxonomy.get_clothing_metadata_options",
                args: { category, product_type },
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
