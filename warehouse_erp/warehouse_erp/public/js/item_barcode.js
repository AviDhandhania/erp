frappe.ui.form.on("Item", {
    refresh(frm) {
        if (frm.is_new() || frm.doc.has_variants) return;

        const barcode = frm.doc.custom_primary_barcode || (frm.doc.barcodes && frm.doc.barcodes[0] && frm.doc.barcodes[0].barcode);

        if (!barcode) {
            frm.add_custom_button(__("Generate Barcode"), () => {
                frappe.call({
                    method: "warehouse_erp.barcode_generator.generate_barcode_for_item",
                    args: { item_code: frm.doc.name },
                    freeze: true,
                    callback(r) {
                        if (r.message && r.message.barcode) {
                            frappe.show_alert({
                                message: __("Generated Barcode: {0}", [r.message.barcode]),
                                indicator: "green",
                            });
                            frm.reload_doc();
                        }
                    },
                });
            }, __("Barcode"));
        } else {
            frm.add_custom_button(__("Print 45x60 Label"), () => {
                _prompt_and_open_print(frm.doc.name, barcode, "Inventory Label", false);
            }, __("Barcode"));

            frm.add_custom_button(__("Print Clothing Hang Tag"), () => {
                _prompt_and_open_print(frm.doc.name, barcode, "Clothing Hang Tag", false);
            }, __("Barcode"));

            frm.add_custom_button(__("Download Label PDF"), () => {
                _prompt_and_open_print(frm.doc.name, barcode, "Inventory Label", true);
            }, __("Barcode"));

            frm.add_custom_button(__("Download Hang Tag PDF"), () => {
                _prompt_and_open_print(frm.doc.name, barcode, "Clothing Hang Tag", true);
            }, __("Barcode"));

            frm.add_custom_button(__("View Barcode History"), () => {
                frappe.set_route("barcode-management", { barcode: barcode });
            }, __("Barcode"));
        }
    },
});

function _prompt_and_open_print(item_code, barcode, layout_type, as_pdf) {
    frappe.prompt(
        [
            {
                fieldname: "qty",
                fieldtype: "Int",
                label: __("Label Quantity"),
                default: 1,
                reqd: 1,
            },
            {
                fieldname: "packed_on",
                fieldtype: "Date",
                label: __("Packing Date"),
                default: frappe.datetime.get_today(),
                description: __("Only Month and Year will be printed on the label (leave blank to omit)"),
            },
        ],
        (values) => {
            const qty = Math.max(1, cint(values.qty || 1));
            const endpoint = as_pdf
                ? "/api/method/warehouse_erp.barcode_printing.download_labels_pdf"
                : "/api/method/warehouse_erp.barcode_printing.render_labels_html";
            const params = new URLSearchParams({
                item_code: item_code,
                barcode: barcode,
                qty: String(qty),
                layout_type: layout_type,
                auto_print: as_pdf ? "0" : "1",
            });
            if (values.packed_on) {
                params.set("packed_on", values.packed_on);
            }
            window.open(`${endpoint}?${params.toString()}`, "_blank");
        },
        __("Print {0}", [layout_type]),
        __("Print")
    );
}
