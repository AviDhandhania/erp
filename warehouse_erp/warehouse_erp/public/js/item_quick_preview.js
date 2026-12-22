(() => {
	const _cache = new Map();

	function fetchItemPreview(itemCode, cb) {
		const code = String(itemCode || "").trim();
		if (!code) return cb(null);
		if (_cache.has(code)) return cb(_cache.get(code));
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

	function toLinkPreviewData(d) {
		const out = {
			preview_image: d.image || "",
			preview_title: d.item_name || d.item_code,
			name: d.item_code,
		};
		if (d.article_number) out[__("Article No")] = d.article_number;
		if (d.size) out[__("Size")] = d.size;
		if (d.colour) out[__("Colour")] = d.colour;
		if (d.brand) out[__("Brand")] = d.brand;
		if (d.category) out[__("Category")] = d.category;
		if (d.product_type) out[__("Product Type")] = d.product_type;
		if (d.fit) out[__("Fit")] = d.fit;
		if (d.pattern) out[__("Pattern")] = d.pattern;
		if (d.barcode) out[__("Barcode")] = d.barcode;
		return out;
	}

	function patchLinkPreview() {
		if (!frappe.ui || !frappe.ui.LinkPreview || frappe.ui.LinkPreview.prototype.__clothingPatched) {
			return false;
		}
		const proto = frappe.ui.LinkPreview.prototype;
		proto.__clothingPatched = true;

		const origGetPreviewData = proto.get_preview_data;
		proto.get_preview_data = function () {
			if (this.doctype !== "Item") {
				return origGetPreviewData.call(this);
			}
			return new Promise((resolve) => {
				fetchItemPreview(this.docname, (d) => {
					resolve(d ? toLinkPreviewData(d) : null);
				});
			});
		};

		const origGetImageHtml = proto.get_image_html;
		proto.get_image_html = function (preview_data) {
			if (this.doctype !== "Item") {
				return origGetImageHtml.call(this, preview_data);
			}
			const e = frappe.utils.escape_html;
			if (preview_data.preview_image) {
				return `<div style="width:100%;margin-bottom:8px;">
					<img src="${e(preview_data.preview_image)}" alt="${e(preview_data.preview_title || "")}" style="width:100%;height:220px;object-fit:cover;border-radius:8px;border:1px solid var(--border-color);display:block;background:#f8f9fa;" />
				</div>`;
			}
			return `<div style="width:100%;height:120px;border-radius:8px;border:1px dashed var(--border-color);display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:12px;margin-bottom:8px;">${__("No Clothing Image")}</div>`;
		};

		const origGetPopoverHtml = proto.get_popover_html;
		proto.get_popover_html = function (preview_data) {
			const html = origGetPopoverHtml.call(this, preview_data);
			if (this.doctype !== "Item") return html;
			// Stack image above title cleanly for Item preview
			return html.replace(
				'<div class="preview-header">',
				'<div class="preview-header" style="display:block;">'
			);
		};

		return true;
	}

	if (!patchLinkPreview()) {
		$(document).ready(patchLinkPreview);
	}
})();
