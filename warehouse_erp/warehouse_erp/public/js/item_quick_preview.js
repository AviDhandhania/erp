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

	function renderItemPhotosSection(frm) {
		const field = frm.fields_dict.custom_item_photos_html;
		if (!field || !field.$wrapper) return;
		const $w = field.$wrapper;
		const codes = [
			...new Set(
				(frm.doc.items || frm.doc.locations || [])
					.map((r) => (r.item_code || "").trim())
					.filter(Boolean)
			),
		];
		if (!codes.length) {
			$w.html(
				`<div class="text-muted" style="font-size:12px;padding:8px 0;">${__("Add an item above to view its clothing photo and details here.")}</div>`
			);
			return;
		}

		Promise.all(
			codes.map(
				(code) =>
					new Promise((resolve) => {
						fetchItemPreview(code, (d) => resolve(d));
					})
			)
		).then((items) => {
			const valid = items.filter(Boolean);
			if (!valid.length) {
				$w.html("");
				return;
			}
			const e = frappe.utils.escape_html;
			const cards = valid
				.map((d) => {
					const img = d.image
						? `<img src="${e(d.image)}" alt="${e(d.item_name || d.item_code)}" style="width:100%;height:170px;object-fit:contain;border-radius:6px;background:#fff;border:1px solid var(--border-color);margin-bottom:8px;display:block;" />`
						: `<div style="width:100%;height:170px;border-radius:6px;border:1px dashed var(--border-color);display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:12px;margin-bottom:8px;">${__("No Clothing Image")}</div>`;

					const rows = [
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
								`<div style="display:flex;justify-content:space-between;font-size:11px;padding:2px 0;border-bottom:1px solid var(--border-color, #f0f0f0);">
									<span class="text-muted">${e(lbl)}</span>
									<span style="font-weight:500;">${e(val)}</span>
								</div>`
						)
						.join("");

					return `
						<div style="border:1px solid var(--border-color);border-radius:8px;padding:10px;background:var(--card-bg, #fff);">
							${img}
							<div style="font-weight:600;font-size:13px;line-height:1.3;">${e(d.item_code)}</div>
							<div class="text-muted" style="font-size:12px;margin-bottom:6px;">${e(d.item_name || "")}</div>
							<div>${rows}</div>
						</div>
					`;
				})
				.join("");

			$w.html(`
				<div style="display:grid;grid-template-columns:repeat(auto-fill, minmax(220px, 1fr));gap:12px;padding:6px 0 10px;">
					${cards}
				</div>
			`);
		});
	}

	[
		"Purchase Order",
		"Purchase Receipt",
		"Purchase Invoice",
		"Sales Order",
		"Delivery Note",
		"Sales Invoice",
		"Stock Entry",
		"Stock Reconciliation",
	].forEach((dt) => {
		frappe.ui.form.on(dt, {
			refresh(frm) {
				renderItemPhotosSection(frm);
			},
			items_add(frm) {
				setTimeout(() => renderItemPhotosSection(frm), 80);
			},
			items_remove(frm) {
				setTimeout(() => renderItemPhotosSection(frm), 80);
			},
			items_on_form_rendered(frm) {
				renderItemPhotosSection(frm);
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
		"Stock Reconciliation Item",
	].forEach((cdt) => {
		frappe.ui.form.on(cdt, {
			item_code(frm) {
				setTimeout(() => renderItemPhotosSection(frm), 120);
			},
		});
	});
})();
