frappe.ui.form.on("Pick List", {
	refresh(frm) {
		warehouse_erp.hide_fields(
			frm,
			[
				"naming_series",
				"ignore_pricing_rule",
				"consider_rejected_warehouses",
				"prompt_qty",
				"group_same_items",
				"print_settings_section",
				"letter_head",
				"select_print_heading",
				"more_info",
			],
			{
				locations: ["sales_order_item", "material_request_item", "product_bundle_item"],
			}
		);

		const roles = new Set(frappe.user_roles || []);
		const is_admin =
			frappe.session.user === "Administrator" ||
			roles.has("System Manager") ||
			roles.has("Clothing Business Administrator");
		if (is_admin) return;

		if (frm.doc.docstatus === 1) {
			setTimeout(() => {
				frm.remove_custom_button(__("Sales Invoice"), __("Create"));
			}, 50);
		}
	},
});
