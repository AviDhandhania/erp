frappe.ui.form.on("Stock Entry", {
	refresh(frm) {
		warehouse_erp.hide_fields(
			frm,
			[
				"naming_series",
				"total_outgoing_value",
				"total_incoming_value",
				"value_difference",
				"total_additional_costs",
				"additional_costs_section",
				"accounting_dimensions_section",
				"project",
				"cost_center",
				"bom_info_section",
				"printing_settings",
				"more_info",
			],
			{
				items: [
					"basic_rate",
					"basic_amount",
					"additional_cost",
					"valuation_rate",
					"amount",
					"expense_account",
					"cost_center",
				],
			}
		);

		warehouse_erp.hide_non_warehouse_buttons(frm);
	},
});
