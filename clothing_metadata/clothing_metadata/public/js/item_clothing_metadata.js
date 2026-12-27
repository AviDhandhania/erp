frappe.ui.form.on("Item", {
    refresh(frm) {
        _sync_clothing_group_visibility(frm);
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
        }
    },
    item_group(frm) {
        _sync_clothing_group_visibility(frm);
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

function _sync_clothing_group_visibility(frm) {
    const grp = (frm.doc.item_group || "").trim();
    const clothingFields = [
        "custom_clothing_metadata_section",
        "custom_article_number",
        "custom_clothing_category",
        "custom_clothing_product_type",
        "custom_clothing_fit",
        "custom_clothing_pattern",
        "custom_clothing_product_images",
        "custom_clothing_product_images_section",
    ];
    if (!grp) {
        clothingFields.forEach((f) => frm.fields_dict[f] && frm.toggle_display(f, false));
        frm.__is_clothing_group = false;
        return;
    }
    frappe.call({
        method: "clothing_metadata.taxonomy.get_clothing_item_defaults",
        args: { item_group: grp },
        callback(r) {
            const data = r.message || {};
            const isClothing = !!data.is_clothing;
            frm.__is_clothing_group = isClothing;
            clothingFields.forEach((f) => frm.fields_dict[f] && frm.toggle_display(f, isClothing));
            if (isClothing) {
                _refresh_clothing_metadata_options(frm);
                _prefill_article_and_item_code(frm);
                _prefill_clothing_defaults(frm, data);
            } else {
                if (frm.is_new() && frm.__prefilled_article && frm.doc.custom_article_number === frm.__prefilled_article) {
                    if (frm.doc.item_code === frm.__prefilled_article) {
                        frm.set_value("item_code", "");
                    }
                    frm.set_value("custom_article_number", "");
                    frm.__prefilled_article = null;
                }
                if (frm.is_new() && frm.__prefilled_brand && frm.doc.brand === frm.__prefilled_brand) {
                    frm.set_value("brand", "");
                    frm.__prefilled_brand = null;
                }
                if (frm.is_new() && frm.__prefilled_variants) {
                    frm.set_value("has_variants", 0);
                    frm.clear_table("attributes");
                    frm.refresh_field("attributes");
                    frm.__prefilled_variants = false;
                }
            }
        },
    });
}

function _prefill_clothing_defaults(frm, data) {
    if (!frm.is_new() || frm.doc.variant_of || !frm.__is_clothing_group) return;

    const defaultBrand = (data.default_brand || "").trim();
    if (defaultBrand && (!frm.doc.brand || frm.doc.brand === frm.__prefilled_brand)) {
        frm.__prefilled_brand = defaultBrand;
        frm.set_value("brand", defaultBrand);
    }

    const attrs = Array.isArray(data.variant_attributes) ? data.variant_attributes : [];
    const hasExistingAttrs = Array.isArray(frm.doc.attributes) && frm.doc.attributes.length > 0;
    if (data.enable_auto_variants && attrs.length && (!hasExistingAttrs || frm.__prefilled_variants)) {
        frm.__prefilled_variants = true;
        if (!frm.doc.has_variants) {
            frm.set_value("has_variants", 1);
        }
        if (frm.doc.variant_based_on !== "Item Attribute") {
            frm.set_value("variant_based_on", "Item Attribute");
        }
        frm.clear_table("attributes");
        attrs.forEach((attr) => {
            const row = frm.add_child("attributes");
            row.attribute = attr;
        });
        frm.refresh_field("attributes");
    }
}

function _prefill_article_and_item_code(frm) {
    if (!frm.is_new() || frm.doc.variant_of || !frm.__is_clothing_group) return;
    if (frm.doc.custom_article_number && frm.doc.item_code) return;
    frappe.call({
        method: "clothing_metadata.taxonomy.preview_next_article_number",
        callback(r) {
            const nextCode = r.message;
            if (!nextCode || !frm.__is_clothing_group) return;
            frm.__prefilled_article = nextCode;
            if (!frm.doc.custom_article_number) {
                frm.set_value("custom_article_number", nextCode);
            }
            if (!frm.doc.item_code) {
                frm.set_value("item_code", nextCode);
            }
        },
    });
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
    if (frm.doc.variant_of || !frm.__is_clothing_group) return;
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
