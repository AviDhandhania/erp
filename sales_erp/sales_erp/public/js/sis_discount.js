(() => {
	const DOCS = ["Sales Order", "Delivery Note", "Sales Invoice"];

	DOCS.forEach((dt) => {
		frappe.ui.form.on(dt, {
			customer(frm) {
				const cust = (frm.doc.customer || "").trim();
				if (!cust) {
					if (frm.__sis_discount_applied) {
						frm.set_value("additional_discount_percentage", 0);
						frm.__sis_discount_applied = 0;
					}
					return;
				}
				frappe.call({
					method: "sales_erp.sis_discount.get_customer_sis_discount",
					args: { customer: cust },
					callback(r) {
						const info = r.message || {};
						if (flt(info.discount_percentage) > 0) {
							const pct = flt(info.discount_percentage);
							frm.__sis_discount_applied = pct;
							frm.set_value("apply_discount_on", "Net Total");
							frm.set_value("additional_discount_percentage", pct);
						} else if (
							frm.__sis_discount_applied &&
							flt(frm.doc.additional_discount_percentage) === flt(frm.__sis_discount_applied)
						) {
							frm.__sis_discount_applied = 0;
							frm.set_value("additional_discount_percentage", 0);
						} else {
							frm.__sis_discount_applied = 0;
						}
					},
				});
			},
		});
	});
})();
