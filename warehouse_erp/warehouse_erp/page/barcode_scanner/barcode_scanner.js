// Copyright (c) 2026, Clothing ERP Contributors
// For license information, please see license.txt

frappe.pages["barcode_scanner"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Barcode Scanner"),
		single_column: true,
	});
	$(wrapper).find(".layout-main-section").addClass("frappe-card");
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
		this.setup_dom();
		this.bind();
		this.init_scanner();
	}

	escape(v) {
		return frappe.utils.escape_html(String(v ?? ""));
	}

	setup_actions() {
		this.page.set_primary_action(__("Scan Barcode"), () => this.trigger_manual_scan(), "search");
		this.page.set_secondary_action(__("Barcode Management"), () => frappe.set_route("barcode-management"));
		this.page.add_inner_button(__("Toggle Camera"), () => this.toggle_camera(), __("Camera"));
		this.page.add_inner_button(__("Clear History"), () => {
			this.history = [];
			this.render_history();
		}, __("Actions"));
	}

	setup_filters() {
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

		const contField = this.page.add_field({
			fieldname: "continuous",
			fieldtype: "Check",
			label: __("Continuous Scan"),
			change: () => {
				if (this.scanner) this.scanner.options.continuousMode = !!contField.get_value();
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

	setup_dom() {
		this.page.main.find(".frappe-list").remove();
		this.page.main.append(`
			<div class="frappe-list bs-list-wrap">
				<div class="bs-scan-row">
					<input type="search" class="form-control" id="manual-barcode-input"
						placeholder="${__("Scan with USB/Bluetooth scanner or type barcode and press Enter...")}"
						autocomplete="off" autofocus>
					<button type="button" class="btn btn-primary btn-sm" id="manual-scan-btn">${__("Lookup")}</button>
					<button type="button" class="btn btn-default btn-sm" id="camera-toggle-btn">${__("Camera")}</button>
				</div>
				<div id="camera-viewport-wrapper" class="bs-camera-wrap" style="display:none;">
					<div class="bs-video-box"><video id="scanner-video-el"></video></div>
					<button type="button" class="btn btn-default btn-xs" id="toggle-torch-btn">${__("Toggle Torch")}</button>
					<button type="button" class="btn btn-danger btn-xs" id="stop-camera-btn">${__("Stop Camera")}</button>
				</div>
				<div id="scan-result-box" class="bs-result-box" style="display:none;"></div>
				<div class="result">
					<header class="level list-row-head text-muted">
						<div class="level-left list-header-subject">
							<div class="list-row-col ellipsis list-subject level"><span>${__("Barcode")}</span></div>
							<div class="list-row-col ellipsis hidden-xs"><span>${__("Item Code")}</span></div>
							<div class="list-row-col ellipsis hidden-xs"><span>${__("Item Name")}</span></div>
							<div class="list-row-col ellipsis hidden-xs"><span>${__("Time")}</span></div>
							<div class="list-row-col ellipsis bs-col-num hidden-xs"><span>${__("Stock")}</span></div>
						</div>
						<div class="level-right">
							<span class="list-count" id="bs-history-count">0 of 0</span>
						</div>
					</header>
					<div class="frappe-list-rows" id="scan-history-rows">
						<div class="no-result text-muted flex justify-center align-center" style="padding: 40px;">
							${__("No scans recorded in this session yet.")}
						</div>
					</div>
				</div>
			</div>
		`);
		this.$root = this.page.main.find(".bs-list-wrap");
	}

	bind() {
		this.$root.find("#manual-scan-btn").on("click", () => this.trigger_manual_scan());
		this.$root.find("#manual-barcode-input").on("keypress", (e) => {
			if (e.which === 13) {
				e.preventDefault();
				this.trigger_manual_scan();
			}
		});
		this.$root.find("#camera-toggle-btn").on("click", () => this.toggle_camera());
		this.$root.find("#stop-camera-btn").on("click", () => this.stop_camera());
		this.$root.find("#toggle-torch-btn").on("click", () => this.toggle_torch());
		setTimeout(() => this.$root.find("#manual-barcode-input").focus(), 100);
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
		const $input = this.$root.find("#manual-barcode-input");
		const val = ($input.val() || "").trim();
		if (!val) return;
		$input.val("");
		this.handle_scan(val);
		$input.focus();
	}

	async handle_scan(rawText) {
		const $box = this.$root.find("#scan-result-box").show();
		$box.html(`<div class="text-muted">${__("Looking up barcode...")}</div>`);
		const { message: res } = await frappe.call({
			method: "warehouse_erp.barcode_scanning.scan_barcode",
			args: { barcode_text: rawText },
		});
		if (!res || !res.found) {
			if (this.scanner) this.scanner.playErrorTone();
			$box.html(`<div class="alert alert-warning" style="margin:0;">${this.escape(res?.message || __("Barcode not found"))}</div>`);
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
		const wh = (p.warehouse_stock || [])
			.map((b) => `<span class="indicator-pill blue" style="margin-right:4px;">${this.escape(b.warehouse)}: ${flt(b.actual_qty)}</span>`)
			.join("") || `<span class="text-muted">${__("No stock on hand")}</span>`;

		this.$root.find("#scan-result-box").html(`
			<div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:10px; align-items:flex-start;">
				<div>
					<h4 style="margin:0 0 4px;">
						<a href="/desk/item/${encodeURIComponent(p.item_code)}">${this.escape(p.item_name)}</a>
						<small class="text-muted">(${this.escape(p.item_code)})</small>
					</h4>
					<div style="font-size:12.5px; margin-bottom:6px;">
						<code>${this.escape(p.barcode)}</code> (${this.escape(p.barcode_type)}) &middot;
						${__("Article")}: <b>${this.escape(p.article_number || "-")}</b> &middot;
						${__("Size")}: <b>${this.escape(p.size || "-")}</b> &middot;
						${__("Colour")}: <b>${this.escape(p.colour || "-")}</b> &middot;
						${__("MRP")}: <b>${format_currency(p.mrp || 0)}</b>
					</div>
					<div>${wh}</div>
				</div>
				<div style="display:flex; gap:4px;">
					<a class="btn btn-default btn-xs" target="_blank" href="/api/method/warehouse_erp.barcode_printing.render_labels_html?item_code=${encodeURIComponent(p.item_code)}&barcode=${encodeURIComponent(p.barcode)}&layout_type=Inventory%20Label&auto_print=1">${__("45x60 Label")}</a>
					<a class="btn btn-default btn-xs" target="_blank" href="/api/method/warehouse_erp.barcode_printing.render_labels_html?item_code=${encodeURIComponent(p.item_code)}&barcode=${encodeURIComponent(p.barcode)}&layout_type=Clothing%20Hang%20Tag&auto_print=1">${__("Hang Tag")}</a>
					<button type="button" class="btn btn-primary btn-xs" onclick="frappe.set_route('barcode-management', {barcode: '${this.escape(p.barcode)}'})">${__("History")}</button>
				</div>
			</div>
		`);
	}

	render_history() {
		const $rows = this.$root.find("#scan-history-rows");
		this.$root.find("#bs-history-count").text(__("{0} of {0}", [this.history.length]));
		if (!this.history.length) {
			$rows.html(`<div class="no-result text-muted flex justify-center align-center" style="padding: 40px;">${__("No scans recorded in this session yet.")}</div>`);
			return;
		}
		$rows.html(
			this.history.map((h) => `
				<div class="list-row-container" tabindex="1">
					<div class="level list-row">
						<div class="level-left ellipsis">
							<div class="list-row-col ellipsis list-subject level">
								<span class="level-item bold ellipsis"><code>${this.escape(h.barcode)}</code></span>
							</div>
							<div class="list-row-col ellipsis hidden-xs">
								<a href="/desk/item/${encodeURIComponent(h.item_code)}">${this.escape(h.item_code)}</a>
							</div>
							<div class="list-row-col ellipsis hidden-xs"><span>${this.escape(h.item_name)}</span></div>
							<div class="list-row-col ellipsis hidden-xs"><span>${this.escape(h.time)}</span></div>
							<div class="list-row-col ellipsis bs-col-num hidden-xs"><span>${flt(h.qty)}</span></div>
						</div>
					</div>
				</div>
			`).join("")
		);
	}

	toggle_camera() {
		if (this.isCameraActive) this.stop_camera();
		else this.start_camera();
	}

	start_camera() {
		const $wrap = this.$root.find("#camera-viewport-wrapper");
		const videoEl = this.$root.find("#scanner-video-el")[0];
		if (!this.scanner || !videoEl) return;
		$wrap.show();
		this.isCameraActive = true;
		this.scanner.startCamera(videoEl).catch(() => {
			this.stop_camera();
			frappe.msgprint(__("Could not access camera."));
		});
	}

	stop_camera() {
		this.$root.find("#camera-viewport-wrapper").hide();
		this.isCameraActive = false;
		if (this.scanner) this.scanner.stopCamera();
	}

	toggle_torch() {
		if (!this.scanner) return;
		this.isTorchActive = !this.isTorchActive;
		this.scanner.toggleTorch(this.isTorchActive);
	}
}
