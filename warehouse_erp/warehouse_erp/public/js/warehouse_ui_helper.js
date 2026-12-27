frappe.provide("warehouse_erp");

warehouse_erp.is_warehouse_only_user = function () {
	const roles = frappe.user_roles || [];
	return (
		roles.includes("Clothing Warehouse Manager") &&
		!roles.includes("System Manager") &&
		!roles.includes("Administrator")
	);
};

warehouse_erp.hide_fields = function (frm, fields = [], child_fields = {}) {
	if (!warehouse_erp.is_warehouse_only_user()) return;

	fields.forEach((fieldname) => {
		if (frm.fields_dict[fieldname]) {
			frm.set_df_property(fieldname, "hidden", 1);
		}
	});

	Object.entries(child_fields).forEach(([table_field, cols]) => {
		const grid = frm.fields_dict[table_field]?.grid;
		if (!grid) return;
		cols.forEach((col) => {
			grid.update_docfield_property(col, "hidden", 1);
		});
		grid.refresh();
	});
};

warehouse_erp.hide_gst_and_ewaybill_ui = function (frm) {
	if (!warehouse_erp.is_warehouse_only_user()) return;

	setTimeout(() => {
		$(document).find(".form-sidebar .ic-sandbox-mode").remove();
		frm.page.inner_toolbar.find('[data-label="e-Waybill"]').remove();
		frm.dashboard?.wrapper
			?.find(".form-message:contains('e-Waybill'), .form-message:contains('GST')")
			.remove();
	}, 150);
};

warehouse_erp.hide_non_warehouse_buttons = function (frm) {
	if (!warehouse_erp.is_warehouse_only_user()) return;

	setTimeout(() => {
		frm.remove_custom_button(__("Accounting Ledger"), __("View"));
		frm.remove_custom_button(__("Sales Invoice"), __("Create"));
		frm.remove_custom_button(__("Installation Note"), __("Create"));
		frm.remove_custom_button(__("Payment"), __("Create"));
		frm.remove_custom_button(__("Payment Request"), __("Create"));
	}, 150);
};

$(document).on("page-change", () => {
	if (!warehouse_erp.is_warehouse_only_user()) return;
	setTimeout(() => {
		$(document)
			.find(
				'.standard-sidebar-item[data-name="Location Allocations"], ' +
					'.standard-sidebar-item[data-name="Warehouses"], ' +
					'.sidebar-item-container[item-name="Location Allocations"], ' +
					'.sidebar-item-container[item-name="Warehouses"], ' +
					'a[href*="warehouse-location-allocation"]'
			)
			.closest(".sidebar-item-container, .standard-sidebar-item, .link-item, .ce-block")
			.hide();
	}, 200);
});

$(document).ready(() => {
	if (frappe.search && frappe.search.utils && typeof frappe.search.utils.get_pages === "function") {
		const origGetPages = frappe.search.utils.get_pages.bind(frappe.search.utils);
		frappe.search.utils.get_pages = function (keywords) {
			const results = origGetPages(keywords) || [];
			const q = (keywords || "").trim().toLowerCase();
			if (q && "barcode management".includes(q) && frappe.model.can_read("Barcode Registry")) {
				const already = results.some(
					(r) => Array.isArray(r.route) && (r.route[0] === "barcode-management" || r.route[1] === "Barcode Registry")
				);
				if (!already) {
					results.unshift({
						type: "Page",
						label: __("Open Barcode Management"),
						value: __("Open Barcode Management"),
						match: "Barcode Management",
						index: 999,
						route: ["List", "Barcode Registry"],
					});
				}
			}
			return results;
		};
	}

	// Fix India Compliance ItemQuickEntryForm race where empty/stale onchange clears gst_hsn_code
	const proto = frappe.ui?.form?.ItemQuickEntryForm?.prototype;
	if (proto && typeof proto.set_hsn_from_item_group === "function" && !proto.__hsn_fix_applied) {
		proto.__hsn_fix_applied = true;
		proto.set_hsn_from_item_group = function () {
			const item_group_field = this.dialog?.fields_dict?.item_group;
			if (!item_group_field) return;

			item_group_field.df.onchange = async () => {
				const group = (
					(typeof item_group_field.get_value === "function"
						? item_group_field.get_value()
						: item_group_field.value) || ""
				).trim();
				if (!group) return;

				const res = await frappe.db.get_value("Item Group", group, "gst_hsn_code");
				const hsn = res?.message?.gst_hsn_code;
				if (hsn) {
					this.dialog.set_value("gst_hsn_code", hsn);
				}
			};
		};
	}
});
