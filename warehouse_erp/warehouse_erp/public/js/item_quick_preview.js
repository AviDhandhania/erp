(() => {
	const _cache = new Map();

	function fetchItemPreview(itemCode, cb) {
		const code = String(itemCode || "").trim();
		if (!code) {
			cb(null);
			return;
		}
		if (_cache.has(code)) {
			cb(_cache.get(code));
			return;
		}
		frappe.call({
			method: "warehouse_erp.barcode_purchasing.get_item_quick_preview",
			args: { item_code: code },
			callback(r) {
				const data = r.message && r.message.item_code ? r.message : null;
				if (data) _cache.set(code, data);
				cb(data);
			},
		});
	}

	function buildPreviewHtml(d) {
		const e = frappe.utils.escape_html;
		const img = d.image
			? `<img src="${e(d.image)}" alt="${e(d.item_name)}" style="width:56px;height:56px;object-fit:cover;border-radius:6px;border:1px solid var(--border-color);flex-shrink:0;" />`
			: `<div style="width:56px;height:56px;border-radius:6px;border:1px dashed var(--border-color);display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:11px;flex-shrink:0;">No Img</div>`;

		const pills = [
			d.article_number ? `Article: ${e(d.article_number)}` : "",
			d.size ? `Size: ${e(d.size)}` : "",
			d.colour ? `Colour: ${e(d.colour)}` : "",
			d.brand ? e(d.brand) : "",
			d.category ? e(d.category) : "",
			d.product_type ? e(d.product_type) : "",
			d.fit ? e(d.fit) : "",
			d.barcode ? `Barcode: ${e(d.barcode)}` : "",
		]
			.filter(Boolean)
			.map((txt) => `<span class="indicator-pill gray" style="font-size:11px;">${txt}</span>`)
			.join(" ");

		return `
			<div class="erp-item-quick-preview" style="display:flex;align-items:center;gap:12px;padding:8px 12px;margin:6px 0 8px;border:1px solid var(--border-color);border-radius:8px;background:var(--subtle-fg);">
				${img}
				<div style="min-width:0;flex:1;">
					<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
						<div style="font-weight:600;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
							${e(d.item_name)} <span class="text-muted" style="font-weight:400;font-size:12px;">(${e(d.item_code)})</span>
						</div>
						<button type="button" class="btn btn-xs btn-default erp-preview-close" title="${__("Hide")}">&times;</button>
					</div>
					<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:5px;">
						${pills}
					</div>
				</div>
			</div>
		`;
	}

	function showFormItemPreview(frm, itemCode, tableField) {
		const field = frm.fields_dict[tableField || "items"] || frm.fields_dict.items || frm.fields_dict.locations;
		if (!field || !field.$wrapper) return;
		const $wrap = field.$wrapper;
		$wrap.find(".erp-item-quick-preview").remove();
		if (!itemCode) return;

		fetchItemPreview(itemCode, (data) => {
			if (!data) return;
			$wrap.find(".erp-item-quick-preview").remove();
			const $card = $(buildPreviewHtml(data));
			$card.find(".erp-preview-close").on("click", () => $card.remove());
			$wrap.prepend($card);
		});
	}

	window.clothingErpShowItemPreview = function ($container, itemCode) {
		if (!$container || !$container.length) return;
		$container.find(".erp-item-quick-preview").remove();
		if (!itemCode) return;
		fetchItemPreview(itemCode, (data) => {
			if (!data) return;
			$container.find(".erp-item-quick-preview").remove();
			const $card = $(buildPreviewHtml(data));
			$card.find(".erp-preview-close").on("click", () => $card.remove());
			$container.html($card);
		});
	};

	const ITEM_CHILD_TABLES = [
		{ dt: "Purchase Order Item", field: "items" },
		{ dt: "Purchase Receipt Item", field: "items" },
		{ dt: "Purchase Invoice Item", field: "items" },
		{ dt: "Sales Order Item", field: "items" },
		{ dt: "Delivery Note Item", field: "items" },
		{ dt: "Sales Invoice Item", field: "items" },
		{ dt: "Stock Entry Detail", field: "items" },
		{ dt: "Pick List Item", field: "locations" },
		{ dt: "Stock Reconciliation Item", field: "items" },
	];

	ITEM_CHILD_TABLES.forEach(({ dt, field }) => {
		frappe.ui.form.on(dt, {
			item_code(frm, cdt, cdn) {
				const row = locals[cdt][cdn];
				if (row && row.item_code) {
					showFormItemPreview(frm, row.item_code, field);
				}
			},
			form_render(frm, cdt, cdn) {
				const row = locals[cdt][cdn];
				if (row && row.item_code) {
					showFormItemPreview(frm, row.item_code, field);
				}
			},
		});
	});
})();
