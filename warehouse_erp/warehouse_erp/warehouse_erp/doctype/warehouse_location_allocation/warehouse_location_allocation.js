frappe.ui.form.on("Warehouse Location Allocation", {
	setup(frm) {
		frm.set_query("location_warehouse", "locations", () => ({
			filters: {
				name: ["!=", frm.doc.warehouse || ""],
			},
		}));
	},
});
