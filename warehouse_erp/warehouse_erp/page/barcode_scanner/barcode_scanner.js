frappe.pages["barcode_scanner"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Barcode Scanner"),
		single_column: true,
	});
	frappe.require("/assets/warehouse_erp/js/clothing_scanner.js", () => {
		new BarcodeScannerPage(page);
	});
};

class BarcodeScannerPage {
	constructor(page) {
		this.page = page;
		this.scanner = null;
		this.history = [];
		this.isCameraActive = false;
		this.isTorchActive = false;
		this.context = "lookup";

		this.setup_actions();
		this.setup_filters();
		this.setup_body();
		this.init_scanner();
	}

	escape(v) {
		return frappe.utils.escape_html(String(v ?? ""));
	}

	setup_actions() {
		this.page.set_primary_action(__("Lookup Barcode"), () => this.trigger_manual_scan(), "search");
		this.page.set_secondary_action(__("Barcode Management"), () =>
			frappe.set_route("List", "Barcode Registry")
		);
		this.page.add_inner_button(__("Toggle Camera"), () => this.toggle_camera(), __("Camera"));
		this.page.add_inner_button(
			__("Clear History"),
			() => {
				this.history = [];
				this.render_history();
			},
			__("Actions")
		);
	}

	setup_filters() {
		this.barcodeField = this.page.add_field({
			fieldname: "barcode_input",
			fieldtype: "Data",
			label: __("Scan or Enter Barcode"),
			placeholder: __("Scan barcode & press Enter..."),
		});
		if (this.barcodeField && this.barcodeField.$input) {
			this.barcodeField.$input.on("keypress", (e) => {
				if (e.which === 13) {
					e.preventDefault();
					this.trigger_manual_scan();
				}
			});
			setTimeout(() => this.barcodeField.$input.focus(), 120);
		}

		const ctxField = this.page.add_field({
			fieldname: "context",
			fieldtype: "Select",
			label: __("Operation Context"),
			options: [
				{ label: __("Item Lookup / Catalog Verification"), value: "lookup" },
				{ label: __("Picking Verification"), value: "picking" },
				{ label: __("Customer Returns Intake"), value: "returns" },
				{ label: __("Quality Cycle / Inspection"), value: "quality" },
				{ label: __("Warehouse Location Bin"), value: "location" },
			],
			default: "lookup",
			change: () => {
				this.context = ctxField.get_value() || "lookup";
				if (this.scanner) this.scanner.options.operationContext = this.context;
			},
		});

		const soundField = this.page.add_field({
			fieldname: "sound",
			fieldtype: "Check",
			label: __("Sound Feedback"),
			default: 1,
			change: () => {
				if (this.scanner) this.scanner.options.soundEnabled = !!soundField.get_value();
			},
		});
	}

	setup_body() {
		this.$body = this.page.main;
		this.$body.css("padding", "20px 24px");
		this.$body.html(`
			<div id="bs-camera-card" class="frappe-card" style="display:none; padding:16px; border:1px solid #e5e7eb; border-radius:10px; background:#fff; margin-bottom:20px; text-align:center;">
				<div style="max-width:440px; margin:0 auto 12px; border-radius:8px; overflow:hidden; background:#000;">
					<video id="scanner-video-el" style="width:100%; display:block;"></video>
				</div>
				<button type="button" class="btn btn-default btn-xs" id="toggle-torch-btn">${__("Toggle Torch")}</button>
				<button type="button" class="btn btn-danger btn-xs" id="stop-camera-btn">${__("Stop Camera")}</button>
			</div>

			<div id="bs-result-card" style="display:none; margin-bottom:20px;"></div>

			<div class="frappe-card" style="padding:0; border:1px solid #e5e7eb; border-radius:10px; background:#fff; overflow:hidden;">
				<div style="padding:14px 16px; border-bottom:1px solid #e5e7eb; display:flex; justify-content:space-between; align-items:center;">
					<span style="font-weight:600; font-size:14px;">${__("Recent Scans")}</span>
					<span class="text-muted" style="font-size:12px;" id="bs-history-count">0 ${__("scans")}</span>
				</div>
				<div id="bs-history-body"></div>
			</div>
		`);

		this.$body.find("#stop-camera-btn").on("click", () => this.stop_camera());
		this.$body.find("#toggle-torch-btn").on("click", () => this.toggle_torch());
		this.render_history();
	}

	init_scanner() {
		if (typeof ClothingScanner === "undefined") return;
		this.scanner = new ClothingScanner({
			operationContext: this.context,
			continuousMode: false,
			soundEnabled: true,
			onScan: (rawText) => this.handle_scan(rawText),
		});
	}

	trigger_manual_scan() {
		const val = (this.barcodeField?.get_value() || "").trim();
		if (!val) return;
		this.barcodeField.set_value("");
		this.handle_scan(val);
		if (this.barcodeField.$input) this.barcodeField.$input.focus();
	}

	async handle_scan(rawText) {
		const $card = this.$body.find("#bs-result-card").show();
		$card.html(`
			<div class="frappe-card" style="padding:16px; border:1px solid #e5e7eb; border-radius:10px; background:#fff;">
				<span class="text-muted">${__("Looking up barcode...")}</span>
			</div>
		`);
		const { message: res } = await frappe.call({
			method: "warehouse_erp.barcode_scanning.scan_barcode",
			args: { barcode_text: rawText },
		});
		if (!res || !res.found) {
			if (this.scanner) this.scanner.playErrorTone();
			$card.html(`
				<div class="frappe-card" style="padding:16px; border:1px solid #f59e0b; border-radius:10px; background:#fffbeb;">
					<span class="indicator-pill orange">${__("Not Found")}</span>
					<span style="margin-left:8px;">${this.escape(res?.message || __("Barcode not found"))}</span>
				</div>
			`);
			return;
		}
		if (this.scanner) this.scanner.playSuccessTone();
		this.history.unshift({
			time: frappe.datetime.now_time(),
			barcode: res.barcode,
			item_code: res.item_code,
			item_name: res.item_name,
			qty: res.total_stock_qty,
		});
		this.history = this.history.slice(0, 20);
		this.render_result(res);
		this.render_history();
	}

	render_result(p) {
		const wh =
			(p.warehouse_stock || [])
				.map(
					(b) =>
						`<span class="indicator-pill blue" style="margin-right:6px;">${this.escape(b.warehouse)}: ${flt(b.actual_qty)}</span>`
				)
				.join("") || `<span class="text-muted">${__("No stock on hand")}</span>`;

		this.$body.find("#bs-result-card").html(`
			<div class="frappe-card" style="padding:18px; border:1px solid #e5e7eb; border-radius:10px; background:#fff;">
				<div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:12px; align-items:flex-start;">
					<div>
						<div style="font-size:16px; font-weight:700; margin-bottom:4px;">
							<a href="/desk/item/${encodeURIComponent(p.item_code)}">${this.escape(p.item_name)}</a>
							<span class="text-muted" style="font-weight:400; font-size:13px;">(${this.escape(p.item_code)})</span>
						</div>
						<div style="font-size:12.5px; color:#4b5563; margin-bottom:10px;">
							<code>${this.escape(p.barcode)}</code> (${this.escape(p.barcode_type)}) &middot;
							${__("Article")}: <b>${this.escape(p.article_number || "-")}</b> &middot;
							${__("Size")}: <b>${this.escape(p.size || "-")}</b> &middot;
							${__("Colour")}: <b>${this.escape(p.colour || "-")}</b> &middot;
							${__("MRP")}: <b>${format_currency(p.mrp || 0)}</b>
						</div>
						<div>${wh}</div>
					</div>
					<div style="display:flex; gap:6px;">
						<button type="button" class="btn btn-default btn-sm bs-print-btn" data-layout="Inventory Label" data-item="${this.escape(p.item_code)}" data-barcode="${this.escape(p.barcode)}">${__("45x60 Label")}</button>
						<button type="button" class="btn btn-default btn-sm bs-print-btn" data-layout="Clothing Hang Tag" data-item="${this.escape(p.item_code)}" data-barcode="${this.escape(p.barcode)}">${__("Hang Tag")}</button>
						<button type="button" class="btn btn-primary btn-sm" onclick="frappe.set_route('List', 'Barcode Registry', {barcode: '${this.escape(p.barcode)}'})">${__("Registry")}</button>
					</div>
				</div>
			</div>
		`);
		$card.find(".bs-print-btn").on("click", (e) => {
			const $btn = $(e.currentTarget);
			const itemCode = $btn.attr("data-item");
			const bcode = $btn.attr("data-barcode");
			const layout = $btn.attr("data-layout");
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
						item_code: itemCode,
						barcode: bcode,
						layout_type: layout,
						auto_print: "1",
					});
					if (v.packed_on) params.set("packed_on", v.packed_on);
					window.open(`/api/method/warehouse_erp.barcode_printing.render_labels_html?${params.toString()}`, "_blank");
				},
				__("Print {0}", [layout]),
				__("Print")
			);
		});
	}

	render_history() {
		const $body = this.$body.find("#bs-history-body");
		this.$body.find("#bs-history-count").text(__("{0} scans", [this.history.length]));
		if (!this.history.length) {
			$body.html(`<div class="text-muted text-center" style="padding:36px 16px;">${__("No scans recorded in this session yet.")}</div>`);
			return;
		}
		const rows = this.history
			.map(
				(h) => `
				<tr>
					<td><code>${this.escape(h.barcode)}</code></td>
					<td><a href="/desk/item/${encodeURIComponent(h.item_code)}">${this.escape(h.item_code)}</a></td>
					<td>${this.escape(h.item_name)}</td>
					<td class="text-muted">${this.escape(h.time)}</td>
					<td class="text-right"><b>${flt(h.qty)}</b></td>
				</tr>`
			)
			.join("");
		$body.html(`
			<table class="table table-hover" style="margin-bottom:0; font-size:13px;">
				<thead style="background:var(--subtle-fg);">
					<tr>
						<th style="padding:10px 16px;">${__("Barcode")}</th>
						<th style="padding:10px 16px;">${__("Item Code")}</th>
						<th style="padding:10px 16px;">${__("Item Name")}</th>
						<th style="padding:10px 16px;">${__("Time")}</th>
						<th style="padding:10px 16px;" class="text-right">${__("Stock")}</th>
					</tr>
				</thead>
				<tbody>${rows}</tbody>
			</table>
		`);
	}

	toggle_camera() {
		this.isCameraActive ? this.stop_camera() : this.start_camera();
	}

	async start_camera() {
		if (!this.scanner) return;
		this.$body.find("#bs-camera-card").show();
		try {
			await this.scanner.startCameraScan(document.getElementById("scanner-video-el"));
			this.isCameraActive = true;
		} catch (e) {
			frappe.msgprint({ title: __("Camera Error"), indicator: "red", message: this.escape(e.message || e) });
			this.stop_camera();
		}
	}

	stop_camera() {
		if (this.scanner) this.scanner.stopCameraScan();
		this.isCameraActive = false;
		this.isTorchActive = false;
		this.$body.find("#bs-camera-card").hide();
	}

	async toggle_torch() {
		if (!this.scanner) return;
		this.isTorchActive = !this.isTorchActive;
		await this.scanner.toggleTorch(this.isTorchActive);
	}
}
