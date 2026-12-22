frappe.ui.form.on("Item", {
    refresh(frm) {
        _refresh_clothing_metadata_options(frm);
        _prefill_article_and_item_code(frm);
        _update_hsn_tax_summary(frm);
        if (
            frappe.user.has_role("System Manager") ||
            frappe.user.has_role("Clothing Business Administrator")
        ) {
            frm.add_custom_button(
                __("Clothing Metadata Settings"),
                () => frappe.set_route("Form", "Clothing Metadata Settings"),
                __("Clothing Metadata")
            );
            if (frm.doc.gst_hsn_code) {
                frm.add_custom_button(
                    __("Set HSN Tax"),
                    () => _open_set_hsn_tax_dialog(frm),
                    __("Clothing Metadata")
                );
            }
        }
    },
    gst_hsn_code(frm) {
        _update_hsn_tax_summary(frm);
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

function _open_set_hsn_tax_dialog(frm) {
    const hsn = (frm.doc.gst_hsn_code || "").trim();
    if (!hsn) {
        frappe.msgprint(__("Please select an HSN/SAC code first."));
        return;
    }
    const d = new frappe.ui.Dialog({
        title: __("Set GST Tax for HSN {0}", [hsn]),
        fields: [
            {
                fieldname: "item_tax_template",
                fieldtype: "Link",
                options: "Item Tax Template",
                label: __("Item Tax Template"),
                reqd: 1,
            },
            {
                fieldname: "tax_category",
                fieldtype: "Link",
                options: "Tax Category",
                label: __("Tax Category (Optional)"),
            },
        ],
        primary_action_label: __("Save HSN Tax"),
        primary_action(values) {
            frappe.call({
                method: "clothing_metadata.taxonomy.set_hsn_tax_template",
                type: "POST",
                args: {
                    hsn_code: hsn,
                    item_tax_template: values.item_tax_template,
                    tax_category: values.tax_category || "",
                },
                freeze: true,
                callback(r) {
                    d.hide();
                    frm.set_value("custom_hsn_tax_summary", r.message || "");
                    frappe.show_alert({
                        message: __("Updated GST tax for HSN {0}", [hsn]),
                        indicator: "green",
                    });
                },
            });
        },
    });
    d.show();
}

function _update_hsn_tax_summary(frm) {
    if (!frm.fields_dict.custom_hsn_tax_summary) return;
    const hsn = (frm.doc.gst_hsn_code || "").trim();
    if (!hsn) {
        frm.set_value("custom_hsn_tax_summary", "");
        return;
    }
    frappe.call({
        method: "clothing_metadata.taxonomy.get_hsn_tax_summary",
        args: { hsn_code: hsn },
        callback(r) {
            frm.set_value("custom_hsn_tax_summary", r.message || "");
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
