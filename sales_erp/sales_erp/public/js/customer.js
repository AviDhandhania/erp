frappe.ui.form.on("Customer", {
	customer_group(frm) {
		if (!frm.fields_dict.custom_sis_discount_percentage) return;
		const grp = (frm.doc.customer_group || "").trim();
		if (grp === "SIS (Shop-in-Shop)") {
			if (!flt(frm.doc.custom_sis_discount_percentage)) {
				frappe.call({
					method: "sales_erp.sis_discount.get_customer_sis_discount",
					callback(r) {
						const defPct = flt(r.message?.default_sis_discount_percentage);
						if (defPct > 0 && !flt(frm.doc.custom_sis_discount_percentage)) {
							frm.__prefilled_sis_discount = defPct;
							frm.set_value("custom_sis_discount_percentage", defPct);
						}
					},
				});
			}
		} else if (
			frm.__prefilled_sis_discount &&
			flt(frm.doc.custom_sis_discount_percentage) === flt(frm.__prefilled_sis_discount)
		) {
			frm.__prefilled_sis_discount = 0;
			frm.set_value("custom_sis_discount_percentage", 0);
		}
	},
	refresh(frm) {
		const roles = new Set(frappe.user_roles || []);
		const is_admin =
			frappe.session.user === "Administrator" ||
			roles.has("System Manager") ||
			roles.has("Clothing Business Administrator");
		if (is_admin || !roles.has("Clothing Regional Sales Manager")) return;

		const hidden_labels = new Set([
			"Overview",
			"Accounting",
			"Tax",
			"Items",
			"Settings",
			"More Info",
			"Connections",
			"Portal Users",
		]);

		setTimeout(() => {
			if (!frm.page || !frm.page.wrapper) return;
			const $tabs = frm.page.wrapper.find(".form-tabs .nav-item");
			$tabs.each(function () {
				const $li = $(this);
				const label = ($li.find(".nav-link").text() || "").trim();
				if (hidden_labels.has(label)) {
					$li.hide();
				}
			});
			// If Overview was active, switch to Details tab
			const $active = frm.page.wrapper.find(".form-tabs .nav-link.active");
			if (hidden_labels.has(($active.text() || "").trim())) {
				frm.page.wrapper
					.find(".form-tabs .nav-link")
					.filter((_, el) => ($(el).text() || "").trim() === "Details")
					.trigger("click");
			}
		}, 50);
	},
});
