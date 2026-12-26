["Purchase Invoice", "Purchase Receipt"].forEach((dt) => {
    frappe.ui.form.on(dt, {
        refresh(frm) {
            if (frm.doc.docstatus !== 0) return;
            frm.add_custom_button(
                __("Import e-Way Bill"),
                () => _open_ewaybill_import_dialog(frm),
                __("Get Items From")
            );
        },
    });
});

function _open_ewaybill_import_dialog(frm) {
    const d = new frappe.ui.Dialog({
        title: __("Import Details from e-Way Bill (PDF / JSON / Text)"),
        fields: [
            {
                fieldname: "ewaybill_file",
                fieldtype: "Attach",
                label: __("Upload e-Way Bill PDF or JSON"),
                description: __("Upload the e-Way Bill PDF downloaded from the GST portal or JSON file."),
            },
            {
                fieldname: "raw_text",
                fieldtype: "Small Text",
                label: __("Or Paste e-Way Bill Text / JSON"),
            },
        ],
        primary_action_label: __("Extract & Fill"),
        primary_action(values) {
            if (!values.ewaybill_file && !values.raw_text) {
                frappe.msgprint(__("Please upload an e-Way Bill PDF/JSON or paste text."));
                return;
            }
            frappe.call({
                method: "warehouse_erp.ewaybill_extractor.extract_ewaybill_data",
                args: {
                    file_url: values.ewaybill_file || "",
                    raw_text: values.raw_text || "",
                },
                freeze: true,
                callback(r) {
                    const data = r.message || {};
                    if (data.matched_supplier) {
                        frm.set_value("supplier", data.matched_supplier);
                    }
                    if (data.document_no && frm.fields_dict.bill_no) {
                        frm.set_value("bill_no", data.document_no);
                    }
                    if (data.document_date && frm.fields_dict.bill_date) {
                        frm.set_value("bill_date", data.document_date);
                    }
                    if (data.ewaybill_no && frm.fields_dict.ewaybill) {
                        frm.set_value("ewaybill", data.ewaybill_no);
                    }
                    if (data.vehicle_no && frm.fields_dict.vehicle_no) {
                        frm.set_value("vehicle_no", data.vehicle_no);
                    }
                    if (data.mode_of_transport && frm.fields_dict.mode_of_transport) {
                        frm.set_value("mode_of_transport", data.mode_of_transport);
                    }

                    const e = frappe.utils.escape_html;
                    const summary = [
                        `<b>${__("e-Way Bill No")}:</b> ${e(data.ewaybill_no || "-")}`,
                        `<b>${__("Supplier")}:</b> ${e(data.matched_supplier || data.supplier_name || "-")} (${e(data.supplier_gstin || "-")})`,
                        `<b>${__("Invoice No / Date")}:</b> ${e(data.document_no || "-")} / ${e(data.document_date || "-")}`,
                        `<b>${__("Primary HSN")}:</b> ${e(data.hsn_code || "-")}`,
                        `<b>${__("Total Value")}:</b> ${format_currency(data.total_value || 0)}`,
                        `<b>${__("Vehicle / Mode")}:</b> ${e(data.vehicle_no || "-")} (${e(data.mode_of_transport || "-")})`,
                    ].join("<br>");

                    frappe.msgprint({
                        title: __("e-Way Bill Extracted"),
                        message: summary,
                        indicator: "green",
                    });
                    d.hide();
                },
            });
        },
    });
    d.show();
}
