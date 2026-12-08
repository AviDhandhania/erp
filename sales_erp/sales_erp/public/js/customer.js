frappe.ui.form.on("Customer", {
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
