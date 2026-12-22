frappe.listview_settings["Barcode Registry"] = {
	add_fields: ["item_code", "item_name", "article_number", "brand", "size", "colour", "mrp", "print_count", "status"],
	get_indicator(doc) {
		if (doc.status === "Active") return [__("Active"), "green", "status,=,Active"];
		if (doc.status === "Discontinued") return [__("Discontinued"), "orange", "status,=,Discontinued"];
		return [__("Deleted"), "red", "status,=,Deleted"];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Print 45x60 Labels"), () => _bm_batch_print(listview, "Inventory Label"), __("Print"));
		listview.page.add_inner_button(__("Print Hang Tags"), () => _bm_batch_print(listview, "Clothing Hang Tag"), __("Print"));
		listview.page.add_inner_button(__("Print by Purchase Receipt"), () => _bm_pr_print(), __("Print"));

		const is_admin =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("System Manager") ||
			frappe.user.has_role("Clothing Business Administrator");
		if (is_admin) {
			listview.page.add_inner_button(__("Scan / Lookup"), () => _bm_lookup_dialog(), __("Actions"));
			listview.page.add_inner_button(__("Products Without Barcodes"), () => _bm_missing_dialog(listview), __("Actions"));
			listview.page.add_inner_button(__("Sync Existing Barcodes"), () => _bm_sync(listview), __("Actions"));
			listview.page.add_inner_button(__("Barcode Settings"), () => frappe.set_route("Form", "Barcode Settings"), __("Actions"));
		}
	},
	button: {
		show(doc) {
			return !!doc.name;
		},
		get_label() {
			return __("Print 45x60");
		},
		get_description(doc) {
			return __("Print 45x60mm label for {0}", [doc.name]);
		},
		action(doc) {
			frappe.prompt(
				[
					{
						fieldname: "qty",
						fieldtype: "Int",
						label: __("Label Quantity"),
						default: 1,
						reqd: 1,
					},
					{
						fieldname: "packed_on",
						fieldtype: "Date",
						label: __("Packing Date"),
						default: frappe.datetime.get_today(),
						description: __("Only Month and Year will be printed on the label (leave blank to omit)"),
					},
				],
				(v) => {
					const params = new URLSearchParams({
						item_code: doc.item_code,
						barcode: doc.name,
						qty: String(Math.max(1, cint(v.qty || 1))),
						layout_type: "Inventory Label",
						auto_print: "1",
					});
					if (v.packed_on) params.set("packed_on", v.packed_on);
					window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
				},
				__("Print 45x60 Label"),
				__("Print")
			);
		},
	},
};

function _bm_batch_print(listview, layout_type) {
	const selected = listview.get_checked_items().map((d) => ({
		item_code: d.item_code,
		barcode: d.name,
		qty: 1,
	}));
	if (!selected.length) {
		frappe.msgprint(__("Select at least one barcode row first."));
		return;
	}
	frappe.prompt(
		[
			{
				fieldname: "packed_on",
				fieldtype: "Date",
				label: __("Packing Date"),
				default: frappe.datetime.get_today(),
				description: __("Only Month and Year will be printed on the label (leave blank to omit)"),
			},
		],
		(v) => {
			const params = new URLSearchParams({
				items: JSON.stringify(selected),
				layout_type,
				auto_print: "1",
			});
			if (v.packed_on) params.set("packed_on", v.packed_on);
			window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
		},
		__("Print {0}", [layout_type]),
		__("Print")
	);
}

function _bm_pr_print() {
	frappe.prompt(
		[
			{ fieldname: "purchase_receipt", fieldtype: "Link", options: "Purchase Receipt", label: __("Purchase Receipt"), reqd: 1 },
			{ fieldname: "layout_type", fieldtype: "Select", label: __("Layout"), options: "Inventory Label\nClothing Hang Tag", default: "Inventory Label", reqd: 1 },
			{
				fieldname: "packed_on",
				fieldtype: "Date",
				label: __("Packing Date"),
				default: frappe.datetime.get_today(),
				description: __("Only Month and Year will be printed on the label (leave blank to omit)"),
			},
		],
		(v) => {
			const params = new URLSearchParams({ purchase_receipt: v.purchase_receipt, layout_type: v.layout_type, auto_print: "1" });
			if (v.packed_on) params.set("packed_on", v.packed_on);
			window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
		},
		__("Print Labels for Purchase Receipt"),
		__("Print")
	);
}

function _bm_sync(listview) {
	frappe.call({
		method: "warehouse_erp.barcode_generator.sync_existing_barcodes_to_registry",
		type: "POST",
		freeze: true,
		callback(r) {
			frappe.show_alert({ message: __("Synced {0} barcode(s)", [r.message?.synced || 0]), indicator: "green" });
			listview.refresh();
		},
	});
}

function _bm_missing_dialog(listview) {
	frappe.call({
		method: "warehouse_erp.barcode_generator.get_items_without_barcodes",
		callback(r) {
			const rows = r.message || [];
			if (!rows.length) {
				frappe.msgprint(__("All active sellable products already have barcodes."));
				return;
			}
			const trs = rows.map((x) => `<tr><td>${frappe.utils.escape_html(x.item_code)}</td><td>${frappe.utils.escape_html(x.item_name)}</td><td>${frappe.utils.escape_html(x.variant_of || "-")}</td></tr>`).join("");
			const d = new frappe.ui.Dialog({
				title: __("Products Without Barcodes ({0})", [rows.length]),
				size: "large",
				fields: [{ fieldname: "tbl", fieldtype: "HTML", options: `<table class="table table-bordered" style="font-size:12px;"><thead><tr><th>Item Code</th><th>Item Name</th><th>Template</th></tr></thead><tbody>${trs}</tbody></table>` }],
				primary_action_label: __("Generate All Barcodes"),
				primary_action() {
					frappe.call({
						method: "warehouse_erp.barcode_generator.bulk_generate_missing_barcodes",
						type: "POST",
						freeze: true,
						callback(res) {
							d.hide();
							frappe.msgprint(__("Generated {0} barcode(s).", [res.message?.generated_count || 0]));
							listview.refresh();
						},
					});
				},
			});
			d.show();
		},
	});
}

function _bm_lookup_dialog() {
	const d = new frappe.ui.Dialog({
		title: __("Barcode Lookup & Tracking History"),
		size: "large",
		fields: [
			{ fieldname: "barcode_text", fieldtype: "Data", label: __("Scan or Enter Barcode / Serial No / Item Code"), reqd: 1 },
			{ fieldname: "result_html", fieldtype: "HTML" },
		],
		primary_action_label: __("Lookup"),
		primary_action(values) {
			frappe.call({
				method: "warehouse_erp.barcode_tracking.get_barcode_history",
				args: { barcode_text: values.barcode_text },
				callback(r) {
					const res = r.message || {};
					const $out = d.fields_dict.result_html.$wrapper;
					if (!res.found) {
						$out.html(`<div class="alert alert-warning">${frappe.utils.escape_html(res.message || __("Not found"))}</div>`);
						return;
					}
					const p = res.product;
					const tl = (res.timeline || []).map((t) => `
						<tr>
							<td>${frappe.utils.escape_html(t.posting_date)}</td>
							<td>${frappe.utils.escape_html(t.event_label)}</td>
							<td>${frappe.utils.escape_html(t.voucher_no)}</td>
							<td>${frappe.utils.escape_html(t.warehouse)}</td>
							<td class="text-right">${t.actual_qty >= 0 ? "+" : ""}${flt(t.actual_qty)}</td>
						</tr>
					`).join("") || `<tr><td colspan="5" class="text-muted text-center">${__("No stock movements yet.")}</td></tr>`;
					$out.html(`
						<div style="margin-bottom:10px;">
							<b>${frappe.utils.escape_html(p.item_name)}</b> (${frappe.utils.escape_html(p.item_code)}) &middot;
							<code>${frappe.utils.escape_html(p.barcode)}</code> &middot;
							MRP: <b>${format_currency(p.mrp || 0)}</b>
						</div>
						<table class="table table-bordered" style="font-size:12px;">
							<thead><tr><th>Date</th><th>Transaction</th><th>Document</th><th>Warehouse</th><th class="text-right">Qty</th></tr></thead>
							<tbody>${tl}</tbody>
						</table>
					`);
				},
			});
		},
	});
	d.show();
}
