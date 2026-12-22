const BARCODE_TX_DOCTYPES = [
    "Purchase Receipt",
    "Purchase Invoice",
    "Stock Entry",
    "Delivery Note",
    "Sales Invoice",
    "Stock Reconciliation",
];

BARCODE_TX_DOCTYPES.forEach((dt) => {
    frappe.ui.form.on(dt, {
        refresh(frm) {
            if (frm.doc.docstatus === 0) {
                frm.add_custom_button(__("Scan Barcode"), () => {
                    _open_universal_scan_dialog(frm);
                }, __("Barcode"));
            }

            if (dt === "Purchase Receipt" && !frm.is_new()) {
                frm.add_custom_button(__("Print All 45x60 Labels"), () => {
                    const params = new URLSearchParams({
                        purchase_receipt: frm.doc.name,
                        layout_type: "Inventory Label",
                        auto_print: "1",
                    });
                    window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
                }, __("Barcode"));

                frm.add_custom_button(__("Print All Hang Tags"), () => {
                    const params = new URLSearchParams({
                        purchase_receipt: frm.doc.name,
                        layout_type: "Clothing Hang Tag",
                        auto_print: "1",
                    });
                    window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
                }, __("Barcode"));

                frm.add_custom_button(__("Download Receipt Labels PDF"), () => {
                    const params = new URLSearchParams({
                        purchase_receipt: frm.doc.name,
                        layout_type: "Inventory Label",
                    });
                    window.open(`/api/method/warehouse_erp.barcode_printing.download_labels_pdf?${params.toString()}`, "_blank");
                }, __("Barcode"));
            }
        },
    });
});

function _open_universal_scan_dialog(frm) {
    const wh = frm.doc.set_warehouse || frm.doc.from_warehouse || frm.doc.to_warehouse || "";
    const d = new frappe.ui.Dialog({
        title: __("Scan Barcode ({0})", [frm.doctype]),
        fields: [
            {
                fieldname: "barcode_input",
                fieldtype: "Data",
                label: __("Scan or Enter Barcode (USB/Bluetooth Scanner Ready)"),
                reqd: 1,
            },
            {
                fieldname: "scan_result_html",
                fieldtype: "HTML",
            },
        ],
        primary_action_label: __("Scan & Add"),
        primary_action(values) {
            _process_scan_for_form(frm, values.barcode_input, wh, d);
        },
    });

    d.show();
    setTimeout(() => {
        const input = d.fields_dict.barcode_input.$input;
        if (input) {
            input.focus();
            input.on("keypress", (e) => {
                if (e.which === 13) {
                    e.preventDefault();
                    const val = input.val();
                    if (val) {
                        _process_scan_for_form(frm, val, wh, d);
                    }
                }
            });
        }
    }, 150);
}

function _process_scan_for_form(frm, barcode_text, warehouse, dialog) {
    frappe.call({
        method: "warehouse_erp.barcode_scanning.scan_barcode",
        args: { barcode_text: barcode_text, warehouse: warehouse || undefined },
        callback(r) {
            const res = r.message || {};
            if (!res.found) {
                frappe.show_alert({ message: res.message || __("Barcode not found"), indicator: "red" });
                dialog.fields_dict.scan_result_html.$wrapper.html(
                    `<div class="alert alert-danger" style="margin-top:8px;">${frappe.utils.escape_html(res.message || "Not found")}</div>`
                );
                return;
            }

            const existing = (frm.doc.items || []).find((row) => row.item_code === res.item_code);
            if (existing) {
                const new_qty = flt(existing.qty || 0) + 1;
                frappe.model.set_value(existing.doctype, existing.name, "qty", new_qty);
                if (existing.custom_barcode !== undefined) {
                    frappe.model.set_value(existing.doctype, existing.name, "custom_barcode", res.barcode);
                }
            } else {
                const row = frm.add_child("items");
                frappe.model.set_value(row.doctype, row.name, "item_code", res.item_code).then(() => {
                    frappe.model.set_value(row.doctype, row.name, "qty", 1);
                    if (row.custom_barcode !== undefined) {
                        frappe.model.set_value(row.doctype, row.name, "custom_barcode", res.barcode);
                    }
                    if (warehouse && row.warehouse !== undefined && !row.warehouse) {
                        frappe.model.set_value(row.doctype, row.name, "warehouse", warehouse);
                    }
                });
            }
            frm.refresh_field("items");

            dialog.fields_dict.scan_result_html.$wrapper.html(`
                <div class="alert alert-success" style="margin-top:8px;">
                    <strong>${frappe.utils.escape_html(res.item_name)}</strong> (${frappe.utils.escape_html(res.item_code)})<br>
                    Art: <b>${frappe.utils.escape_html(res.article_number || "-")}</b> |
                    Size: <b>${frappe.utils.escape_html(res.size || "-")}</b> |
                    Colour: <b>${frappe.utils.escape_html(res.colour || "-")}</b> |
                    MRP: <b>&#8377;${flt(res.mrp).toFixed(2)}</b><br>
                    Available Stock: <b>${flt(res.total_stock_qty)}</b> ${frappe.utils.escape_html(res.stock_uom || "")}
                </div>
            `);
            dialog.set_value("barcode_input", "");
            setTimeout(() => dialog.fields_dict.barcode_input.$input && dialog.fields_dict.barcode_input.$input.focus(), 50);
            frappe.show_alert({ message: __("Added {0}", [res.item_code]), indicator: "green" });
        },
    });
}

const _WAREHOUSE_HIDDEN_PURCHASE_SECTIONS = [
    "address_and_contact_tab",
    "terms_tab",
    "more_info_tab",
    "connections_tab",
    "drop_ship",
    "currency_and_price_list",
    "sec_currency_and_pricelist",
    "pricing_rule_details",
    "section_break_48",
    "taxes_charges_section",
    "taxes_section",
    "section_break_52",
    "sec_tax_breakup",
    "totals",
    "totals_section",
    "base_totals_section",
    "section_break_42",
    "discount_section",
    "discount_and_margin",
    "payment_schedule_section",
    "terms_section_break",
    "accounting_dimensions_section",
    "printing_settings",
    "column_break5",
    "subscription_detail",
    "auto_repeat_section",
    "raw_material_details",
    "sb_last_purchase",
];

function _hide_non_warehouse_purchase_fields(frm) {
    const is_admin =
        frappe.user.has_role("System Manager") ||
        frappe.user.has_role("Clothing Business Administrator");
    if (is_admin) return;
    for (const fieldname of _WAREHOUSE_HIDDEN_PURCHASE_SECTIONS) {
        if (frm.fields_dict[fieldname]) {
            frm.set_df_property(fieldname, "hidden", 1);
        }
    }
}

frappe.ui.form.on("Purchase Receipt", {
    refresh(frm) {
        _hide_non_warehouse_purchase_fields(frm);
        _sync_pr_ordered_quantities(frm);
        frm.__source_items_map = frm.__source_items_map || {};
        (frm.doc.items || []).forEach((row) => {
            if (row.item_code && !frm.__source_items_map[row.item_code]) {
                frm.__source_items_map[row.item_code] = {
                    item_code: row.item_code,
                    ordered_qty: flt(row.custom_ordered_qty || row.qty),
                    uom: row.uom || "",
                    warehouse: row.warehouse || "",
                    purchase_order: row.purchase_order || "",
                    purchase_order_item: row.purchase_order_item || "",
                    purchase_invoice: row.purchase_invoice || "",
                    purchase_invoice_item: row.purchase_invoice_item || "",
                };
            }
        });
        if (frm.is_new() && !(frm.doc.custom_carton_log || []).length) {
            let zeroed = false;
            (frm.doc.items || []).forEach((row) => {
                const fromSource =
                    row.purchase_order ||
                    row.purchase_order_item ||
                    row.purchase_invoice ||
                    row.purchase_invoice_item;
                if (row.item_code && fromSource && !row.__carton_zeroed) {
                    row.__carton_zeroed = true;
                    if (!row.custom_ordered_qty && flt(row.qty) > 0) {
                        row.custom_ordered_qty = flt(row.qty);
                    }
                    if (flt(row.qty) !== 0 || flt(row.received_qty) !== 0) {
                        row.qty = 0;
                        row.received_qty = 0;
                        zeroed = true;
                    }
                }
            });
            if (zeroed) {
                frm.refresh_field("items");
            }
        }
        _setup_carton_log_button(frm);
        _render_po_progress(frm);
    },
    items_on_form_rendered(frm) {
        _sync_pr_ordered_quantities(frm);
    },
});

frappe.ui.form.on("Purchase Order", {
    refresh(frm) {
        _hide_non_warehouse_purchase_fields(frm);
    },
});

frappe.ui.form.on("Purchase Order Item", {
    item_code(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row || !row.item_code) return;
        const dup = (frm.doc.items || []).find(
            (r) => r.name !== row.name && r.item_code === row.item_code
        );
        if (dup) {
            const code = row.item_code;
            frappe.model.set_value(cdt, cdn, "item_code", "");
            frappe.msgprint(
                __("Item {0} is already added in Row #{1}. Please update its quantity instead.", [
                    frappe.utils.escape_html(code),
                    dup.idx,
                ])
            );
        }
    },
});

function _sync_pr_ordered_quantities(frm) {
    const missing = (frm.doc.items || [])
        .filter((r) => r.purchase_order_item && !r.custom_ordered_qty)
        .map((r) => r.purchase_order_item);
    if (!missing.length) return;
    frappe.call({
        method: "warehouse_erp.barcode_purchasing.get_po_ordered_quantities",
        args: { po_items: missing },
        callback(r) {
            const qty_map = r.message || {};
            let changed = false;
            (frm.doc.items || []).forEach((row) => {
                if (row.purchase_order_item && qty_map[row.purchase_order_item] !== undefined) {
                    row.custom_ordered_qty = qty_map[row.purchase_order_item];
                    changed = true;
                }
            });
            if (changed) {
                frm.refresh_field("items");
            }
        },
    });
}

function _render_po_progress(frm) {
    const itemsField = frm.fields_dict.items;
    if (!itemsField || !itemsField.$wrapper) return;
    const $wrap = itemsField.$wrapper;
    const pos = [...new Set((frm.doc.items || []).map((r) => r.purchase_order).filter(Boolean))];
    const pis = [...new Set((frm.doc.items || []).map((r) => r.purchase_invoice).filter(Boolean))];
    if (!pos.length && !pis.length) {
        $wrap.find(".pr-po-progress").remove();
        return;
    }
    frappe.call({
        method: "warehouse_erp.barcode_purchasing.get_pr_source_items",
        args: { purchase_orders: pos, purchase_invoices: pis },
        callback(r) {
            const srcRows = r.message || [];
            if (!srcRows.length) return;
            const receivedMap = {};
            (frm.doc.items || []).forEach((row) => {
                if (row.item_code) {
                    receivedMap[row.item_code] = (receivedMap[row.item_code] || 0) + flt(row.qty);
                }
            });
            const e = frappe.utils.escape_html;
            const trs = srcRows
                .map((s) => {
                    const ord = flt(s.ordered_qty);
                    const rec = flt(receivedMap[s.item_code] || 0);
                    const rem = Math.max(0, ord - rec);
                    const badge =
                        rem === 0
                            ? `<span class="indicator-pill green">${__("Complete")}</span>`
                            : rec > 0
                            ? `<span class="indicator-pill orange">${__("Partial")}</span>`
                            : `<span class="indicator-pill gray">${__("Pending")}</span>`;
                    return `<tr>
                        <td><b>${e(s.item_code)}</b></td>
                        <td class="text-right">${ord}</td>
                        <td class="text-right">${rec}</td>
                        <td class="text-right">${rem}</td>
                        <td>${badge}</td>
                    </tr>`;
                })
                .join("");
            $wrap.find(".pr-po-progress").remove();
            $wrap.prepend(`
                <div class="pr-po-progress" style="margin:6px 0 10px;padding:8px 12px;border:1px solid var(--border-color);border-radius:8px;background:var(--subtle-fg);">
                    <div style="font-weight:600;font-size:12px;margin-bottom:6px;">${__("Order Receiving Progress (All PO/PI Items)")}</div>
                    <table class="table table-bordered" style="margin-bottom:0;font-size:12px;background:var(--card-bg);">
                        <thead>
                            <tr>
                                <th>${__("Item")}</th>
                                <th class="text-right">${__("Ordered")}</th>
                                <th class="text-right">${__("Received")}</th>
                                <th class="text-right">${__("Remaining")}</th>
                                <th>${__("Status")}</th>
                            </tr>
                        </thead>
                        <tbody>${trs}</tbody>
                    </table>
                </div>
            `);
        },
    });
}

function _setup_carton_log_button(frm) {
    const grid = frm.fields_dict.custom_carton_log && frm.fields_dict.custom_carton_log.grid;
    if (!grid || frm.doc.docstatus !== 0) return;
    if (!grid.wrapper.find(".pr-add-carton-btn").length) {
        const $btn = grid.add_custom_button(__("+ Add Carton"), () => _open_add_carton_dialog(frm));
        if ($btn) $btn.addClass("pr-add-carton-btn btn-primary");
    }
}

function _recalc_items_from_carton_log(frm) {
    if (frm.doc.docstatus !== 0) return;
    const totals = {};
    (frm.doc.custom_carton_log || []).forEach((r) => {
        if (!r.item_code) return;
        totals[r.item_code] = (totals[r.item_code] || 0) + cint(r.qty);
    });
    (frm.doc.items || []).forEach((row) => {
        if (row.item_code && Object.prototype.hasOwnProperty.call(totals, row.item_code)) {
            row.qty = totals[row.item_code];
            row.received_qty = totals[row.item_code];
        } else if (row.item_code && (frm.doc.custom_carton_log || []).length) {
            row.qty = 0;
            row.received_qty = 0;
        }
    });
    frm.refresh_field("items");
}

frappe.ui.form.on("Purchase Receipt Carton Log", {
    qty(frm) {
        _recalc_items_from_carton_log(frm);
    },
    custom_carton_log_remove(frm) {
        _recalc_items_from_carton_log(frm);
    },
    print_barcodes(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row) return;
        const cartonNo = (row.carton_no || "").trim();
        const items =
            cartonNo && cartonNo !== "-"
                ? (frm.doc.custom_carton_log || [])
                      .filter((r) => (r.carton_no || "").trim() === cartonNo && r.item_code && cint(r.qty) > 0)
                      .map((r) => ({ item_code: r.item_code, qty: cint(r.qty) }))
                : row.item_code && cint(row.qty) > 0
                ? [{ item_code: row.item_code, qty: cint(row.qty) }]
                : [];
        if (!items.length) {
            frappe.msgprint(__("No items to print for this carton row."));
            return;
        }
        const params = new URLSearchParams({
            items: JSON.stringify(items),
            layout_type: "Inventory Label",
            auto_print: "1",
        });
        window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
    },
});

function _open_add_carton_dialog(frm) {
    const pos = [...new Set((frm.doc.items || []).map((r) => r.purchase_order).filter(Boolean))];
    const pis = [...new Set((frm.doc.items || []).map((r) => r.purchase_invoice).filter(Boolean))];
    const sourceMap = Object.assign({}, frm.__source_items_map || {});

    const openDialog = () => {
        const existingCartons = new Set(
            (frm.doc.custom_carton_log || [])
                .map((r) => (r.carton_no || "").trim())
                .filter((c) => c && c !== "-")
        );
        const nextCartonLabel = `Carton ${existingCartons.size + 1}`;
        const prItemCodes = [
            ...new Set([
                ...Object.keys(sourceMap),
                ...(frm.doc.items || []).map((r) => r.item_code).filter(Boolean),
            ]),
        ];

        const d = new frappe.ui.Dialog({
            title: __("Add Carton"),
            size: "large",
            fields: [
                {
                    fieldname: "carton_no",
                    fieldtype: "Data",
                    label: __("Carton Reference"),
                    default: nextCartonLabel,
                    read_only: 1,
                },
                {
                    fieldname: "items",
                    fieldtype: "Table",
                    label: __("Items in This Carton"),
                    cannot_add_rows: false,
                    in_place_edit: true,
                    reqd: 1,
                    fields: [
                        {
                            fieldname: "item_code",
                            fieldtype: "Link",
                            options: "Item",
                            label: __("Item"),
                            in_list_view: 1,
                            reqd: 1,
                            get_query: () => {
                                const filters = { has_variants: 0, disabled: 0 };
                                if (prItemCodes.length) {
                                    filters.name = ["in", prItemCodes];
                                }
                                return { filters };
                            },
                        },
                        {
                            fieldname: "qty",
                            fieldtype: "Int",
                            label: __("Qty in Carton"),
                            in_list_view: 1,
                            reqd: 1,
                            default: 1,
                        },
                    ],
                },
            ],
            primary_action_label: __("Add Carton & Save"),
            primary_action(values) {
                const cartonRows = (values.items || []).filter((r) => r.item_code && cint(r.qty) > 0);
                if (!cartonRows.length) {
                    frappe.msgprint(__("Please add at least one item with quantity > 0."));
                    return;
                }
                cartonRows.forEach((cr) => {
                    const addQty = cint(cr.qty);
                    const existing = (frm.doc.items || []).find((r) => r.item_code === cr.item_code);
                    if (existing) {
                        const newQty = flt(existing.qty) + addQty;
                        existing.qty = newQty;
                        existing.received_qty = newQty;
                    } else {
                        const src = sourceMap[cr.item_code] || {};
                        const row = frm.add_child("items", {
                            item_code: cr.item_code,
                            qty: addQty,
                            received_qty: addQty,
                            warehouse: src.warehouse || frm.doc.set_warehouse || "",
                            uom: src.uom || "",
                            custom_ordered_qty: src.ordered_qty || 0,
                            purchase_order: src.purchase_order || "",
                            purchase_order_item: src.purchase_order_item || "",
                            purchase_invoice: src.purchase_invoice || "",
                            purchase_invoice_item: src.purchase_invoice_item || "",
                        });
                        frm.script_manager.trigger("item_code", row.doctype, row.name);
                    }
                    if (frm.fields_dict.custom_carton_log) {
                        frm.add_child("custom_carton_log", {
                            carton_no: (values.carton_no || "").trim() || "-",
                            item_code: cr.item_code,
                            qty: addQty,
                            added_by: frappe.session.user,
                            added_on: frappe.datetime.now_datetime(),
                        });
                    }
                });
                // Remove uncounted 0-qty rows before saving so ERPNext does not reject qty=0 rows
                const zeroRows = (frm.doc.items || []).filter((r) => flt(r.qty) <= 0);
                frm.doc.items = (frm.doc.items || []).filter((r) => flt(r.qty) > 0);
                zeroRows.forEach((r) => {
                    if (r.doctype && r.name) {
                        frappe.model.remove_from_locals(r.doctype, r.name);
                    }
                });
                frm.doc.items.forEach((r, i) => {
                    r.idx = i + 1;
                });
                frm.refresh_field("items");
                if (frm.fields_dict.custom_carton_log) {
                    frm.refresh_field("custom_carton_log");
                }
                d.hide();
                frm.save().then(() => {
                    frappe.show_alert({
                        message: __("Carton added{0}.", [values.carton_no ? ` (${values.carton_no})` : ""]),
                        indicator: "green",
                    });
                });
            },
        });
        d.show();
    };

    if (pos.length || pis.length) {
        frappe.call({
            method: "warehouse_erp.barcode_purchasing.get_pr_source_items",
            args: { purchase_orders: pos, purchase_invoices: pis },
            callback(r) {
                (r.message || []).forEach((s) => {
                    if (s.item_code && !sourceMap[s.item_code]) {
                        sourceMap[s.item_code] = s;
                    }
                });
                openDialog();
            },
        });
    } else {
        openDialog();
    }
}
