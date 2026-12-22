frappe.listview_settings["GST HSN Code"] = {
	onload(listview) {
		listview.page.add_inner_button(__("With Taxes Only"), () => {
			frappe.call({
				method: "gst_intelligence.api.get_hsn_codes_with_taxes",
				async callback(r) {
					const names = r.message || [];
					await listview.filter_area.clear();
					if (!names.length) {
						frappe.show_alert({
							message: __("No GST HSN Codes have taxes configured."),
							indicator: "orange",
						});
						return;
					}
					await listview.filter_area.add([["GST HSN Code", "name", "in", names]]);
				},
			});
		});

		listview.page.add_inner_button(__("Show All"), () => {
			listview.filter_area.clear();
		});
	},
};
