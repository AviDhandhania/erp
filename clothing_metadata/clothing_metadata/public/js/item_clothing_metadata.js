frappe.ui.form.on("Item", {
    refresh(frm) {
        _refresh_clothing_metadata_options(frm);
        _prefill_article_and_item_code(frm);
        _render_hsn_tax_editor(frm);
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
        _render_hsn_tax_editor(frm);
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

function _render_hsn_tax_editor(frm) {
    const field = frm.fields_dict.custom_hsn_tax_editor;
    if (!field || !field.$wrapper) return;
    const $w = field.$wrapper;
    const hsn = (frm.doc.gst_hsn_code || "").trim();
    const itemTaxes = (frm.doc.taxes || []).filter((r) => r.item_tax_template);

    if (!hsn && !itemTaxes.length) {
        $w.html("");
        return;
    }

    const render = (hsnRows) => {
        const e = frappe.utils.escape_html;
        const hsnBody = hsnRows.length
            ? hsnRows
                  .map(
                      (r, i) => `
                <tr data-idx="${i}">
                    <td><input type="text" class="form-control input-xs hsn-tpl" value="${e(r.item_tax_template || "")}" placeholder="${__("Item Tax Template")}" /></td>
                    <td><input type="text" class="form-control input-xs hsn-cat" value="${e(r.tax_category || "")}" placeholder="${__("Tax Category (Optional)")}" /></td>
                    <td><span class="indicator-pill blue">${__("From HSN")}</span></td>
                    <td style="width:40px;"><button type="button" class="btn btn-xs btn-default hsn-del" data-idx="${i}">&times;</button></td>
                </tr>`
                  )
                  .join("")
            : `<tr><td colspan="4" class="text-muted text-center" style="font-size:12px;">${__("No taxes configured on HSN {0}", [e(hsn)])}</td></tr>`;

        const itemBody = itemTaxes
            .map(
                (r) => `
            <tr>
                <td>${e(r.item_tax_template)}</td>
                <td>${e(r.tax_category || "—")}</td>
                <td><span class="indicator-pill green">${__("From Item")}</span></td>
                <td></td>
            </tr>`
            )
            .join("");

        $w.html(`
            <div style="border:1px solid var(--border-color);border-radius:8px;padding:10px 12px;margin:6px 0 10px;background:var(--subtle-fg);">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                    <span style="font-weight:600;font-size:12px;">${__("GST Taxes")} ${hsn ? `(${__("HSN")}: ${e(hsn)})` : ""}</span>
                    ${
                        hsn
                            ? `<div style="display:flex;gap:6px;">
                                <button type="button" class="btn btn-xs btn-default hsn-add">${__("+ Add HSN Tax")}</button>
                                <button type="button" class="btn btn-xs btn-primary hsn-save">${__("Save HSN Taxes")}</button>
                               </div>`
                            : ""
                    }
                </div>
                ${
                    hsn
                        ? `<div class="text-muted" style="font-size:11px;margin-bottom:8px;">${__("Note: Saving HSN Taxes updates GST taxes for ALL items using HSN {0}.", [e(hsn)])}</div>`
                        : ""
                }
                <table class="table table-bordered" style="margin-bottom:0;font-size:12px;background:var(--card-bg);">
                    <thead>
                        <tr>
                            <th>${__("Item Tax Template")}</th>
                            <th>${__("Tax Category")}</th>
                            <th style="width:110px;">${__("Source")}</th>
                            <th style="width:40px;"></th>
                        </tr>
                    </thead>
                    <tbody>
                        ${hsn ? hsnBody : ""}
                        ${itemBody}
                    </tbody>
                </table>
            </div>
        `);

        const collectRows = () => {
            const out = [];
            $w.find("tbody tr[data-idx]").each(function () {
                const tpl = ($(this).find(".hsn-tpl").val() || "").trim();
                const cat = ($(this).find(".hsn-cat").val() || "").trim();
                if (tpl) out.push({ item_tax_template: tpl, tax_category: cat });
            });
            return out;
        };

        $w.find(".hsn-add").on("click", () => {
            const cur = collectRows();
            cur.push({ item_tax_template: "", tax_category: "" });
            render(cur);
        });

        $w.find(".hsn-del").on("click", function () {
            const idx = Number($(this).data("idx"));
            const cur = collectRows();
            cur.splice(idx, 1);
            render(cur);
        });

        $w.find(".hsn-save").on("click", () => {
            const rows = collectRows();
            frappe.call({
                method: "clothing_metadata.taxonomy.set_hsn_taxes",
                type: "POST",
                args: { hsn_code: hsn, taxes: JSON.stringify(rows) },
                freeze: true,
                callback(r) {
                    frappe.show_alert({
                        message: __("Updated GST taxes for HSN {0} (applies to all items with this HSN)", [hsn]),
                        indicator: "green",
                    });
                    render(r.message || []);
                },
            });
        });
    };

    if (!hsn) {
        render([]);
        return;
    }
    frappe.call({
        method: "clothing_metadata.taxonomy.get_hsn_taxes",
        args: { hsn_code: hsn },
        callback(r) {
            render(r.message || []);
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
