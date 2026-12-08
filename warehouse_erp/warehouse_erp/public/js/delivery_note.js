frappe.ui.form.on("Delivery Note", {
	refresh(frm) {
		if (frm.doc.is_return && frm.is_new() && !frm._quarantine_wh_applied) {
			frm._quarantine_wh_applied = true;
			frappe.call({
				method: "warehouse_erp.returns.get_quarantine_warehouse_for_company",
				args: { company: frm.doc.company },
				callback(r) {
					const wh = r?.message;
					if (!wh) return;
					frm.set_value("set_warehouse", wh);
					(frm.doc.items || []).forEach((row) => {
						frappe.model.set_value(row.doctype, row.name, "warehouse", wh);
					});
				},
			});
		}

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
				"section_break_49",
				"apply_discount_on",
				"additional_discount_percentage",
				"discount_amount",
				"base_discount_amount",
				"accounting_dimensions_section",
				"project",
				"cost_center",
				"terms_section_break",
				"tc_name",
				"terms",
				"printing_settings",
				"sales_team_section_break",
				"commission_section",
				"subscription_section",
				"more_info",
				"ewaybill",
				"is_export_with_gst",
				"tax_id",
				"tax_category",
				"other_charges_calculation",
				"item_wise_tax_details",
				"section_gst_breakup",
				"gst_breakup_table",
				"billing_address_gstin",
				"gst_category",
				"company_gstin",
				"gst_transporter_id",
				"gst_vehicle_type",
				"gst_section",
				"ecommerce_gstin",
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
					"incoming_rate",
					"gst_hsn_code",
					"item_tax_template",
					"gst_treatment",
					"taxable_value",
					"gst_details_section",
					"igst_rate",
					"cgst_rate",
					"sgst_rate",
					"cess_rate",
					"cess_non_advol_rate",
					"igst_amount",
					"cgst_amount",
					"sgst_amount",
					"cess_amount",
					"cess_non_advol_amount",
					"item_tax_rate",
				],
			}
		);

		warehouse_erp.hide_gst_and_ewaybill_ui(frm);
		warehouse_erp.hide_non_warehouse_buttons(frm);

		if (frm.doc.docstatus === 1 && !frm.is_new()) {
			frappe.db.get_value("Delivery Handoff", { delivery_note: frm.doc.name }, "name").then((r) => {
				const existing = r?.message?.name;
				if (existing) {
					frm.add_custom_button(
						__("Delivery Handoff"),
						() => frappe.set_route("Form", "Delivery Handoff", existing),
						__("View")
					);
				} else {
					frm.add_custom_button(
						__("Delivery Handoff"),
						() => {
							frappe.new_doc("Delivery Handoff", {
								delivery_note: frm.doc.name,
								customer: frm.doc.customer,
								customer_name: frm.doc.customer_name,
								company: frm.doc.company,
								transporter_name: frm.doc.transporter_name || "",
								vehicle_no: frm.doc.vehicle_no || "",
								lr_no: frm.doc.lr_no || "",
								lr_date: frm.doc.lr_date || "",
							});
						},
						__("Create")
					);
				}
			});
		}
	},
});
