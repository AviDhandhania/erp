(() => {
	const _cache = new Map();
	let _hoverTimer = null;
	let _hideTimer = null;
	let _activeCode = "";

	function disableNativeItemLinkPreview() {
		if (frappe.boot && Array.isArray(frappe.boot.link_preview_doctypes)) {
			frappe.boot.link_preview_doctypes = frappe.boot.link_preview_doctypes.filter(
				(d) => d !== "Item"
			);
		}
	}
	disableNativeItemLinkPreview();
	$(document).ready(disableNativeItemLinkPreview);

	function getPopover() {
		let $pop = $("#erp-item-hover-popover");
		if (!$pop.length) {
			$pop = $(`
				<div id="erp-item-hover-popover" style="
					display:none;
					position:fixed;
					z-index:1060;
					width:310px;
					background:var(--card-bg, #fff);
					border:1px solid var(--border-color, #d1d8dd);
					border-radius:10px;
					box-shadow:0 12px 32px rgba(0,0,0,0.18);
					padding:12px;
					pointer-events:auto;
				"></div>
			`).appendTo("body");

			$pop.on("mouseenter", () => {
				if (_hideTimer) {
					clearTimeout(_hideTimer);
					_hideTimer = null;
				}
			});
			$pop.on("mouseleave", () => scheduleHide());
		}
		return $pop;
	}

	function scheduleHide() {
		if (_hoverTimer) {
			clearTimeout(_hoverTimer);
			_hoverTimer = null;
		}
		if (_hideTimer) clearTimeout(_hideTimer);
		_hideTimer = setTimeout(() => {
			_activeCode = "";
			$("#erp-item-hover-popover").hide();
		}, 160);
	}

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

	function renderPopover(d, anchorEl) {
		disableNativeItemLinkPreview();
		$(".link-preview-popover").hide();
		const e = frappe.utils.escape_html;
		const $pop = getPopover();

		const imgHtml = d.image
			? `<img src="${e(d.image)}" alt="${e(d.item_name)}" style="width:100%;height:240px;object-fit:contain;border-radius:8px;border:1px solid var(--border-color);margin-bottom:10px;background:#fff;display:block;" />`
			: `<div style="width:100%;height:130px;border-radius:8px;border:1px dashed var(--border-color);display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:12px;margin-bottom:10px;">${__("No Clothing Image")}</div>`;

		const details = [
			[__("Article No"), d.article_number],
			[__("Size"), d.size],
			[__("Colour"), d.colour],
			[__("Brand"), d.brand],
			[__("Category"), d.category],
			[__("Product Type"), d.product_type],
			[__("Fit"), d.fit],
			[__("Pattern"), d.pattern],
			[__("Barcode"), d.barcode],
		]
			.filter(([, val]) => val)
			.map(
				([lbl, val]) =>
					`<div style="display:flex;justify-content:space-between;font-size:12px;padding:2px 0;border-bottom:1px solid var(--border-color, #f0f0f0);">
						<span class="text-muted">${e(lbl)}</span>
						<span style="font-weight:500;">${e(val)}</span>
					</div>`
			)
			.join("");

		$pop.html(`
			${imgHtml}
			<div style="font-weight:600;font-size:13px;line-height:1.3;">${e(d.item_name)}</div>
			<div class="text-muted" style="font-size:11px;margin-bottom:6px;">${e(d.item_code)}</div>
			<div>${details}</div>
		`);

		const rect = anchorEl.getBoundingClientRect();
		const popW = 310;
		const popH = $pop.outerHeight() || 380;
		let left = rect.right + 10;
		if (left + popW > window.innerWidth - 12) {
			left = Math.max(12, rect.left - popW - 10);
		}
		let top = rect.top;
		if (top + popH > window.innerHeight - 12) {
			top = Math.max(12, window.innerHeight - popH - 12);
		}
		$pop.css({ left: `${left}px`, top: `${top}px`, display: "block" });
	}

	function extractItemCodeFromEl(el) {
		const $el = $(el);
		// 1. Awesomplete / Link dropdown option inside an item_code / Item Link field
		const $li = $el.closest(".awesomplete li, ul[role='listbox'] li");
		if ($li.length && $li.closest('[data-fieldname="item_code"], [data-target="Item"], .awesomplete').length) {
			const strong = $li.find("strong").first().text() || $li.text();
			const code = String(strong || "").trim().split(/[\s,]+/)[0];
			if (code) return code;
		}
		// 2. Link to Item
		const $link = $el.closest('a[data-doctype="Item"], a[href*="/app/item/"], a[href*="/desk/item/"]');
		if ($link.length) {
			const dv = $link.attr("data-value") || $link.attr("data-name");
			if (dv) return dv.trim();
			const href = $link.attr("href") || "";
			const m = href.match(/\/(?:app|desk)\/item\/([^/?#]+)/);
			if (m) return decodeURIComponent(m[1]);
		}
		// 3. Input with data-target="Item"
		const $inp = $el.closest('input[data-target="Item"]');
		if ($inp.length && $inp.val()) {
			return String($inp.val()).trim();
		}
		// 4. Grid cell / field for item_code
		const $cell = $el.closest('[data-fieldname="item_code"]');
		if ($cell.length && !$cell.hasClass("grid-heading-row")) {
			const val =
				$cell.find("input").val() ||
				$cell.find("a").attr("data-value") ||
				$cell.find(".static-area").text() ||
				$cell.text();
			const cleaned = String(val || "").trim().split("\n")[0].trim();
			if (cleaned && cleaned !== "Item" && cleaned !== "Item Code") return cleaned;
		}
		return "";
	}

	const HOVER_SELECTOR = [
		'[data-fieldname="item_code"]',
		'input[data-target="Item"]',
		'a[data-doctype="Item"]',
		'a[href*="/app/item/"]',
		'a[href*="/desk/item/"]',
		'[data-fieldname="item_code"] .awesomplete li',
		'[data-fieldname="item_code"] ul[role="listbox"] li',
	].join(", ");

	$(document).on("mouseenter", HOVER_SELECTOR, function () {
		const code = extractItemCodeFromEl(this);
		if (!code) return;
		if (_hideTimer) {
			clearTimeout(_hideTimer);
			_hideTimer = null;
		}
		if (_activeCode === code && $("#erp-item-hover-popover").is(":visible")) return;
		if (_hoverTimer) clearTimeout(_hoverTimer);
		const target = this;
		_hoverTimer = setTimeout(() => {
			_activeCode = code;
			fetchItemPreview(code, (data) => {
				if (data && _activeCode === code) {
					renderPopover(data, target);
				}
			});
		}, 550);
	});

	$(document).on("mouseleave", HOVER_SELECTOR, function () {
		scheduleHide();
	});

	// Ensure Photo column cells never clip 56px images
	if (!$("#erp-photo-col-style").length) {
		$(`<style id="erp-photo-col-style">
			.grid-row [data-fieldname="custom_item_image"],
			.grid-row [data-fieldname="custom_item_image"] .static-area,
			.grid-row [data-fieldname="custom_item_image"] .field-area {
				height: auto !important;
				max-height: none !important;
				overflow: visible !important;
				padding-top: 2px !important;
				padding-bottom: 2px !important;
			}
			.grid-row:has([data-fieldname="custom_item_image"] img) {
				min-height: 62px !important;
			}
		</style>`).appendTo("head");
	}

	function setPhotoFormatter(frm, childDt) {
		const df = frappe.meta.get_docfield(childDt, "custom_item_image", frm.docname);
		if (df && !df.__photoFormatted) {
			df.__photoFormatted = true;
			df.formatter = (value) => {
				if (!value) return "";
				const e = frappe.utils.escape_html;
				return `<img src="${e(value)}" class="erp-col-item-photo" alt="" style="width:54px;height:54px;object-fit:contain;border-radius:6px;border:1px solid var(--border-color);background:#fff;display:block;margin:2px auto;" />`;
			};
		}
	}

	function decorateGridItemThumbnails(frm) {
		const gridField = frm.fields_dict.items || frm.fields_dict.locations;
		if (!gridField || !gridField.grid || !gridField.grid.wrapper) return;
		const rowsByName = {};
		(frm.doc.items || frm.doc.locations || []).forEach((r) => {
			if (r.name) rowsByName[r.name] = r;
		});

		gridField.grid.wrapper.find(".grid-row:not(.grid-heading-row)").each(function () {
			const $row = $(this);
			const rowName = $row.attr("data-name");
			const docRow = rowName ? rowsByName[rowName] : null;
			const $photoCell = $row.find('[data-fieldname="custom_item_image"]');
			const $itemCell = $row.find('[data-fieldname="item_code"]');
			if (!$photoCell.length) return;
			const code = (docRow && docRow.item_code) || extractItemCodeFromEl($itemCell[0]);
			if (!code) return;
			const $st = $photoCell.find(".static-area");
			const $fa = $photoCell.find(".field-area");
			const hasBoth =
				$photoCell.attr("data-thumb-code") === code &&
				(!$st.length || $st.find(".erp-col-item-photo").length) &&
				(!$fa.length || $fa.find(".erp-col-item-photo").length);
			if (hasBoth) return;
			$photoCell.attr("data-thumb-code", code);
			fetchItemPreview(code, (data) => {
				if (!data || !data.image || $photoCell.attr("data-thumb-code") !== code) return;
				if (docRow && !docRow.custom_item_image) {
					docRow.custom_item_image = data.image;
				}
				const e = frappe.utils.escape_html;
				const imgTag = `<img src="${e(data.image)}" class="erp-col-item-photo" alt="${e(data.item_name || "")}" style="width:54px;height:54px;object-fit:contain;border-radius:6px;border:1px solid var(--border-color);background:#fff;display:block;margin:2px auto;" />`;
				if ($st.length && !$st.find(".erp-col-item-photo").length) $st.html(imgTag);
				if ($fa.length && !$fa.find(".erp-col-item-photo").length) $fa.html(imgTag);
			});
		});
	}

	[
		["Purchase Order", "Purchase Order Item"],
		["Purchase Receipt", "Purchase Receipt Item"],
		["Purchase Invoice", "Purchase Invoice Item"],
		["Sales Order", "Sales Order Item"],
		["Delivery Note", "Delivery Note Item"],
		["Sales Invoice", "Sales Invoice Item"],
		["Stock Entry", "Stock Entry Detail"],
		["Pick List", "Pick List Item"],
		["Stock Reconciliation", "Stock Reconciliation Item"],
	].forEach(([dt, childDt]) => {
		frappe.ui.form.on(dt, {
			onload(frm) {
				setPhotoFormatter(frm, childDt);
			},
			refresh(frm) {
				setPhotoFormatter(frm, childDt);
				setTimeout(() => decorateGridItemThumbnails(frm), 120);
			},
			items_add(frm) {
				setTimeout(() => decorateGridItemThumbnails(frm), 120);
			},
			items_on_form_rendered(frm) {
				setTimeout(() => decorateGridItemThumbnails(frm), 80);
			},
		});
	});

	[
		"Purchase Order Item",
		"Purchase Receipt Item",
		"Purchase Invoice Item",
		"Sales Order Item",
		"Delivery Note Item",
		"Sales Invoice Item",
		"Stock Entry Detail",
		"Pick List Item",
		"Stock Reconciliation Item",
	].forEach((cdt) => {
		frappe.ui.form.on(cdt, {
			item_code(frm) {
				setTimeout(() => decorateGridItemThumbnails(frm), 120);
				setTimeout(() => decorateGridItemThumbnails(frm), 500);
			},
			custom_item_image(frm) {
				setTimeout(() => decorateGridItemThumbnails(frm), 50);
			},
		});
	});
})();
