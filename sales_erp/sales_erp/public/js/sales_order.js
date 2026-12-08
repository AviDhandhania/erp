frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		const roles = new Set(frappe.user_roles || []);
		const is_admin_or_rsm =
			frappe.session.user === "Administrator" ||
			roles.has("System Manager") ||
			roles.has("Clothing Business Administrator") ||
			roles.has("Clothing Regional Sales Manager");
		if (is_admin_or_rsm) return;

		const is_warehouse = roles.has("Clothing Warehouse Manager");

		if (is_warehouse && window.warehouse_erp?.hide_fields) {
			warehouse_erp.hide_fields(
				frm,
				[
					"naming_series",
					"currency_and_price_list",
					"currency",
					"conversion_rate",
					"selling_price_list",
					"price_list_currency",
					"plc_conversion_rate",
					"ignore_pricing_rule",
					"taxes_section",
					"taxes_and_charges",
					"taxes",
					"sec_tax_breakup",
					"totals",
					"base_total",
					"total",
					"net_total",
					"base_net_total",
					"total_taxes_and_charges",
					"base_total_taxes_and_charges",
					"grand_total",
					"base_grand_total",
					"rounding_adjustment",
					"base_rounding_adjustment",
					"rounded_total",
					"base_rounded_total",
					"in_words",
					"base_in_words",
					"disable_rounded_total",
					"advance_paid",
					"additional_discount_section",
					"apply_discount_on",
					"additional_discount_percentage",
					"discount_amount",
					"base_discount_amount",
					"payment_schedule_section",
					"payment_terms_template",
					"payment_schedule",
					"terms_section_break",
					"tc_name",
					"terms",
					"printing_settings",
					"sales_team_section_break",
					"more_info",
					"accounting_dimensions_section",
				],
				{
					items: [
						"rate",
						"amount",
						"base_rate",
						"base_amount",
						"price_list_rate",
						"discount_percentage",
						"discount_amount",
						"net_rate",
						"net_amount",
						"base_net_rate",
						"base_net_amount",
						"billed_amt",
					],
				}
			);
		}

		if (frm.doc.docstatus === 1) {
			setTimeout(() => {
				frm.remove_custom_button(__("Update Items"));
				frm.remove_custom_button(__("Sales Invoice"), __("Create"));
				if (!is_warehouse) {
					frm.remove_custom_button(__("Delivery Note"), __("Create"));
					frm.remove_custom_button(__("Pick List"), __("Create"));
				}
			}, 50);
		}
	},
});
