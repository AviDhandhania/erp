(() => {
	const PT_DOCTYPES = [
		"Stock Entry",
		"Delivery Note",
		"Sales Invoice",
		"Sales Order",
		"Pick List",
	];

	PT_DOCTYPES.forEach((dt) => {
		frappe.ui.form.on(dt, {
			refresh(frm) {
				if (frm.is_new()) return;
				frm.add_custom_button(
					__("Generate PT File"),
					() => {
						const url =
							"/api/method/warehouse_erp.pt_export.download_pt_file?" +
							new URLSearchParams({
								doctype: frm.doctype,
								docname: frm.docname,
							}).toString();
						window.open(url, "_blank");
					},
					__("Actions")
				);
			},
		});
	});
})();
