(() => {
	const AMEND_DOCTYPES = [
		"Purchase Order",
		"Purchase Receipt",
		"Purchase Invoice",
		"Sales Order",
		"Delivery Note",
		"Sales Invoice",
		"Stock Entry",
		"Payment Entry",
		"Journal Entry",
		"Employee Advance",
		"Expense Claim",
	];

	AMEND_DOCTYPES.forEach((dt) => {
		frappe.ui.form.on(dt, {
			refresh(frm) {
				if (frm.doc.docstatus !== 1) return;
				const is_privileged =
					frappe.session.user === "Administrator" ||
					frappe.user.has_role("System Manager") ||
					frappe.user.has_role("Clothing Business Administrator");
				if (!is_privileged) return;

				frm.add_custom_button(__("Amend In-Place"), () => {
					frappe.confirm(
						__(
							"This will reverse posted stock/ledger entries and re-open <strong>{0}</strong> as a Draft with the exact same number (no -1 suffix). Continue?",
							[frappe.utils.escape_html(frm.docname)]
						),
						() => {
							frappe.call({
								method: "warehouse_erp.in_place_amend.reopen_for_amend",
								args: {
									doctype: frm.doctype,
									docname: frm.docname,
								},
								freeze: true,
								freeze_message: __("Re-opening {0} to Draft…", [frm.docname]),
								callback(r) {
									if (!r.exc) {
										frappe.show_alert({
											message: __("{0} is now a Draft and ready to edit.", [frm.docname]),
											indicator: "green",
										});
										frm.reload_doc();
									}
								},
							});
						}
					);
				});
			},
		});
	});
})();
