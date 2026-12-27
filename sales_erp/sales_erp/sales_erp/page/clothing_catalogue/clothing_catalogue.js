frappe.pages["clothing-catalogue"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Apparel Catalog"),
		single_column: true,
	});
	new ClothingCatalogue(page);
};

class ClothingCatalogue {
	constructor(page) {
		this.page = page;
		this.state = {
			page: 1,
			search: "",
			item_group: "",
			brand: "",
			customer: "",
			metadata_filters: {},
		};
		this.metadata_fields = [];
		this.retailers = [];
		this.retailer_filter = { search: "", territory: "", customer_group: "" };
		this.selection = new Map();
		this.order_request_id = null;
		this.customer_exposure = null;
		this.products = new Map();

		this.setup_page_actions();
		this.setup_dom();
		this.bind();
		this.load_filters();
		this.refresh();
	}

	setup_page_actions() {
		this.page.set_secondary_action(__("View Orders"), () => {
			frappe.set_route("List", "Sales Order");
		});
	}

	setup_dom() {
		this.page.main.html(`
			<div class="clothing-catalogue">
				<!-- 1. Store / Retailer Context Banner -->
				<section class="catalogue-store-card frappe-card" aria-label="${__("Retailer Selection")}">
					<div class="store-card-header">
						<div class="store-card-title">
							<span class="store-badge-icon">${frappe.utils.icon("retail", "md")}</span>
							<div>
								<h4>${__("Store & Pricing Context")}</h4>
								<p class="text-muted">${__("Search a store by Name, ID, Territory, Type, or Mobile to load retailer-specific pricing and credit limits")}</p>
							</div>
						</div>
						<div class="store-selected-pill hidden"></div>
					</div>

					<div class="store-finder-grid">
						<div class="store-search-wrap">
							<label class="control-label">${__("Find Store / Retailer")}</label>
							<div class="store-combobox">
								<input
									type="text"
									class="form-control store-search-input"
									placeholder="${__("Search by store name, ID, territory, type, phone, email, or city…")}"
									autocomplete="off"
									aria-label="${__("Search store by name, ID, territory, type, phone, email, or city")}"
								>
								<button type="button" class="btn-clear-store hidden" title="${__("Clear selected store")}" aria-label="${__("Clear selected store")}">&times;</button>
								<div class="store-dropdown hidden" role="listbox"></div>
							</div>
						</div>

						<div>
							<label class="control-label">${__("Filter by Territory")}</label>
							<select class="form-control store-territory-filter">
								<option value="">${__("All Territories")}</option>
							</select>
						</div>

						<div>
							<label class="control-label">${__("Filter by Retailer Type")}</label>
							<select class="form-control store-type-filter">
								<option value="">${__("All Store Types")}</option>
							</select>
						</div>
					</div>

					<div class="store-context-bar hidden"></div>
				</section>

				<!-- 2. Product Search & Attribute Filter Bar -->
				<section class="catalogue-filter-card frappe-card" aria-label="${__("Catalog Filters")}">
					<div class="filter-main-row">
						<div class="filter-search-box">
							<span class="filter-search-icon">${frappe.utils.icon("search", "sm")}</span>
							<input
								class="form-control catalogue-search"
								type="search"
								placeholder="${__("Search by style name, style code, or SKU…")}"
								autocomplete="off"
							>
						</div>
						<select class="form-control catalogue-group"><option value="">${__("All Item Groups")}</option></select>
						<select class="form-control catalogue-brand"><option value="">${__("All Brands")}</option></select>
						<button type="button" class="btn btn-default btn-sm reset-catalogue-filters hidden">${__("Reset")}</button>
					</div>

					<div class="filter-attributes-row"></div>
				</section>

				<!-- 3. Status Strip -->
				<div class="catalogue-status-bar">
					<div class="catalogue-status text-muted" role="status"></div>
				</div>

				<!-- 4. Product Grid -->
				<div class="catalogue-grid"></div>

				<!-- 5. Pagination -->
				<div class="catalogue-pagination"></div>

				<!-- 6. Sticky Order Summary Bar -->
				<div class="catalogue-selection hidden" aria-live="polite"></div>
			</div>
		`);
		this.$root = this.page.main.find(".clothing-catalogue");
	}

	bind() {
		let search_timer;
		this.$root.find(".catalogue-search").on("input", (event) => {
			clearTimeout(search_timer);
			search_timer = setTimeout(() => {
				this.state.search = event.target.value;
				this.state.page = 1;
				this.toggle_reset_button();
				this.refresh();
			}, 250);
		});

		this.$root.find(".catalogue-group, .catalogue-brand").on("change", (event) => {
			const field = event.target.classList.contains("catalogue-group") ? "item_group" : "brand";
			this.state[field] = event.target.value;
			this.state.page = 1;
			this.toggle_reset_button();
			this.refresh();
		});

		this.$root.on("change", "[data-catalogue-filter]", (event) => {
			const key = event.currentTarget.dataset.catalogueFilter;
			const val = event.currentTarget.value;
			if (val) {
				this.state.metadata_filters[key] = val;
			} else {
				delete this.state.metadata_filters[key];
			}
			this.state.page = 1;
			this.toggle_reset_button();
			this.refresh();
		});

		this.$root.find(".reset-catalogue-filters").on("click", () => {
			this.state.search = "";
			this.state.item_group = "";
			this.state.brand = "";
			this.state.metadata_filters = {};
			this.state.page = 1;
			this.$root.find(".catalogue-search").val("");
			this.$root.find(".catalogue-group, .catalogue-brand, [data-catalogue-filter]").val("");
			this.toggle_reset_button();
			this.refresh();
		});

		// Store / Retailer Combobox Events
		const $storeInput = this.$root.find(".store-search-input");
		$storeInput.on("focus", () => {
			const selected = this.retailers.find((r) => r.name === this.state.customer);
			const currentVal = ($storeInput.val() || "").trim();
			if (selected && currentVal === (selected.customer_name || selected.name)) {
				this.retailer_filter.search = "";
			} else {
				this.retailer_filter.search = currentVal;
			}
			this.render_store_dropdown(true);
		});
		$storeInput.on("input", () => {
			this.retailer_filter.search = $storeInput.val() || "";
			this.render_store_dropdown(true);
		});

		this.$root.find(".store-territory-filter").on("change", (e) => {
			this.retailer_filter.territory = e.target.value;
			this.render_store_dropdown(true);
		});

		this.$root.find(".store-type-filter").on("change", (e) => {
			this.retailer_filter.customer_group = e.target.value;
			this.render_store_dropdown(true);
		});

		this.$root.on("click", ".store-option", (e) => {
			const name = e.currentTarget.dataset.retailer;
			this.select_retailer(name);
		});

		this.$root.find(".btn-clear-store").on("click", () => this.select_retailer(""));
		this.$root.on("click", ".btn-change-store", () => {
			this.select_retailer("");
			$storeInput.focus();
		});

		$(document).on("click.catalogueStoreDropdown", (e) => {
			if (!$(e.target).closest(".store-combobox").length) {
				this.$root.find(".store-dropdown").addClass("hidden");
			}
		});

		// Pagination
		this.$root.on("click", "[data-page]", (event) => {
			this.state.page = Number(event.currentTarget.dataset.page);
			this.refresh();
			window.scrollTo({ top: 0, behavior: "smooth" });
		});

		// Quantity input & stepper buttons
		this.$root.on("input", ".variant-qty", (event) => {
			this.update_variant_qty(event.currentTarget);
		});

		this.$root.on("click", ".qty-step-btn", (event) => {
			const $btn = $(event.currentTarget);
			const delta = Number($btn.data("delta"));
			const $input = $btn.closest(".qty-stepper").find(".variant-qty");
			if ($input.prop("disabled")) return;
			const current = Math.max(0, Number($input.val()) || 0);
			const next = Math.max(0, current + delta);
			$input.val(next || "");
			this.update_variant_qty($input[0]);
		});

		this.$root.on("click", ".clear-selection", () => {
			this.selection.clear();
			this.order_request_id = null;
			this.$root.find(".variant-qty").val("");
			this.$root.find("tr.variant-row-selected").removeClass("variant-row-selected");
			this.$root.find(".variant-line-total").text("—");
			this.render_selection();
		});

		this.$root.on("click", ".create-sales-order", () => this.review_and_create_order());
		this.$root.on("click", ".catalogue-photo-trigger", (event) => {
			this.open_gallery(this.products.get(event.currentTarget.dataset.itemCode));
		});
	}

	toggle_reset_button() {
		const has_meta = Object.values(this.state.metadata_filters || {}).some(Boolean);
		const has_filter = Boolean(
			this.state.search ||
			this.state.item_group ||
			this.state.brand ||
			has_meta
		);
		this.$root.find(".reset-catalogue-filters").toggleClass("hidden", !has_filter);
	}

	update_variant_qty(input) {
		const quantity = Math.max(0, Number(input.value) || 0);
		const rate = Number(input.dataset.rate) || 0;
		const currency = input.dataset.currency;
		const $row = $(input).closest("tr");

		if (quantity) {
			this.selection.set(input.dataset.itemCode, {
				item_code: input.dataset.itemCode,
				item_name: input.dataset.itemName || input.dataset.itemCode,
				size: input.dataset.size || "",
				quantity,
				rate,
				currency,
			});
			$row.addClass("variant-row-selected");
			$row.find(".variant-line-total").text(format_currency(quantity * rate, currency));
		} else {
			this.selection.delete(input.dataset.itemCode);
			$row.removeClass("variant-row-selected");
			$row.find(".variant-line-total").text("—");
		}
		this.order_request_id = null;
		this.render_selection();
		this.check_exposure_for_selection();
	}

	check_exposure_for_selection() {
		if (!this.state.customer) return;
		clearTimeout(this._exposure_timer);
		this._exposure_timer = setTimeout(async () => {
			const rows = [...this.selection.values()];
			const proposed_total = rows.reduce((s, r) => s + r.quantity * r.rate, 0);
			try {
				const { message } = await frappe.call({
					method: "sales_erp.ordering.get_retailer_stock_exposure",
					args: { customer: this.state.customer, proposed_total },
				});
				this.customer_exposure = message;
				this.render_selection();
			} catch (e) {
				// ignore
			}
		}, 200);
	}

	async load_filters() {
		const { message } = await frappe.call("sales_erp.catalogue.get_catalogue_filters");
		this.fill_select(".catalogue-group", message.item_groups || []);
		this.fill_select(".catalogue-brand", message.brands || []);
		this.metadata_fields = message.metadata_fields || [];
		const $attrRow = this.$root.find(".filter-attributes-row").empty();
		this.metadata_fields.forEach((field) => {
			if (!field.values || !field.values.length) return;
			const $select = $(
				`<select class="form-control input-sm" data-catalogue-filter="${this.escape(field.key)}">
					<option value="">${__("All {0}", [this.escape(field.label)])}</option>
				</select>`
			);
			field.values.forEach((val) => $select.append($("<option>", { value: val, text: val })));
			$attrRow.append($select);
		});

		this.retailers = message.retailers || [];
		const territories = (message.territories && message.territories.length)
			? message.territories
			: [...new Set(this.retailers.map((r) => r.territory).filter(Boolean))].sort();
		const types = (message.customer_groups && message.customer_groups.length)
			? message.customer_groups
			: [...new Set(this.retailers.map((r) => r.customer_group).filter(Boolean))].sort();
		this.fill_select(".store-territory-filter", territories);
		this.fill_select(".store-type-filter", types);
		this.render_store_dropdown(false);
	}

	fill_select(selector, values) {
		const $select = this.$root.find(selector);
		$select.find("option:not(:first)").remove();
		values.forEach((value) => $select.append($("<option>", { value, text: value })));
	}

	filtered_retailers() {
		const tokens = (this.retailer_filter.search || "")
			.trim()
			.toLowerCase()
			.split(/\s+/)
			.filter(Boolean);
		const terr = this.retailer_filter.territory;
		const grp = this.retailer_filter.customer_group;

		return this.retailers.filter((r) => {
			if (terr && r.territory !== terr) return false;
			if (grp && r.customer_group !== grp) return false;
			if (!tokens.length) return true;
			const addr = (r.primary_address || "").replace(/<[^>]*>/g, " ");
			const haystack = [
				r.name,
				r.customer_name,
				r.territory,
				r.customer_group,
				r.mobile_no,
				r.email_id,
				addr,
			]
				.filter(Boolean)
				.join(" ")
				.toLowerCase();
			return tokens.every((t) => haystack.includes(t));
		});
	}

	render_store_dropdown(show = true) {
		const $dd = this.$root.find(".store-dropdown");
		const matches = this.filtered_retailers();
		if (!show) {
			$dd.addClass("hidden");
			return;
		}
		if (!matches.length) {
			$dd.html(`<div class="store-dropdown-empty text-muted">${__("No matching stores found")}</div>`).removeClass("hidden");
			return;
		}

		const html = matches
			.slice(0, 50)
			.map((r) => {
				const is_active = this.state.customer === r.name ? "active" : "";
				const title = r.customer_name || r.name;
				const sub_parts = [
					r.name !== title ? r.name : null,
					r.territory,
					r.customer_group,
					r.mobile_no,
				].filter(Boolean);
				return `
					<div class="store-option ${is_active}" data-retailer="${this.escape(r.name)}" role="option">
						<div class="store-option-main">
							<strong>${this.escape(title)}</strong>
							${r.customer_group ? `<span class="store-type-chip">${this.escape(r.customer_group)}</span>` : ""}
						</div>
						<div class="store-option-meta text-muted">${this.escape(sub_parts.join(" · "))}</div>
					</div>
				`;
			})
			.join("");
		$dd.html(html).removeClass("hidden");
	}

	async select_retailer(name) {
		this.$root.find(".store-dropdown").addClass("hidden");
		this.state.customer = name || "";
		this.selection.clear();
		this.order_request_id = null;
		this.customer_exposure = null;

		const retailer = this.retailers.find((r) => r.name === this.state.customer);
		const $input = this.$root.find(".store-search-input");
		const $clear = this.$root.find(".btn-clear-store");
		const $bar = this.$root.find(".store-context-bar");

		if (retailer) {
			$input.val(retailer.customer_name || retailer.name);
			$clear.removeClass("hidden");
			try {
				const { message } = await frappe.call({
					method: "sales_erp.ordering.get_retailer_stock_exposure",
					args: { customer: this.state.customer },
				});
				this.customer_exposure = message;
			} catch (e) {
				this.customer_exposure = null;
			}
			this.render_store_context_bar(retailer);
		} else {
			this.retailer_filter.search = "";
			$input.val("");
			$clear.addClass("hidden");
			$bar.addClass("hidden").empty();
		}

		this.state.page = 1;
		this.render_selection();
		this.refresh();
	}

	render_store_context_bar(retailer) {
		const $bar = this.$root.find(".store-context-bar");

		const clean_address = (retailer.primary_address || "")
			.replace(/<br\s*\/?>/gi, ", ")
			.replace(/<[^>]*>/g, "")
			.replace(/\s*,\s*,+/g, ",")
			.replace(/^,\s*|,\s*$/g, "")
			.trim();

		const contact_parts = [
			retailer.mobile_no ? `${__("Ph")}: ${this.escape(retailer.mobile_no)}` : null,
			retailer.email_id ? this.escape(retailer.email_id) : null,
		].filter(Boolean);

		$bar.html(`
			<div class="store-context-grid">
				<div class="store-detail-item">
					<span class="store-detail-label">${__("Store Name")}</span>
					<span class="store-detail-value">
						<strong>${this.escape(retailer.customer_name || retailer.name)}</strong>
						${retailer.name && retailer.name !== retailer.customer_name ? `<small class="text-muted ml-1">(${this.escape(retailer.name)})</small>` : ""}
					</span>
				</div>
				<div class="store-detail-item">
					<span class="store-detail-label">${__("Store Type")}</span>
					<span class="store-detail-value"><span class="indicator-pill blue">${this.escape(retailer.customer_group || "—")}</span></span>
				</div>
				<div class="store-detail-item">
					<span class="store-detail-label">${__("Territory")}</span>
					<span class="store-detail-value">${this.escape(retailer.territory || "—")}</span>
				</div>
				<div class="store-detail-item">
					<span class="store-detail-label">${__("Location / Address")}</span>
					<span class="store-detail-value">${clean_address ? this.escape(clean_address) : `<span class="text-muted">${__("Not specified")}</span>`}</span>
				</div>
				<div class="store-detail-item">
					<span class="store-detail-label">${__("Contact Info")}</span>
					<span class="store-detail-value">${contact_parts.length ? contact_parts.join(" · ") : `<span class="text-muted">${__("Not specified")}</span>`}</span>
				</div>
			</div>
			<button type="button" class="btn btn-default btn-xs btn-change-store">${__("Switch Store")}</button>
		`).removeClass("hidden");
	}

	async refresh() {
		this.$root.find(".catalogue-status").text(__("Loading apparel catalog…"));
		this.$root.find(".catalogue-grid").attr("aria-busy", "true");
		try {
			const { message } = await frappe.call({ method: "sales_erp.catalogue.get_catalogue", args: this.state });
			this.render(message);
		} finally {
			this.$root.find(".catalogue-grid").removeAttr("aria-busy");
		}
	}

	escape(value) {
		return frappe.utils.escape_html(value || "");
	}

	attribute(variant, candidates) {
		const row = (variant.attributes || []).find((entry) => {
			const attribute = entry.attribute.toLowerCase();
			return candidates.some((candidate) => attribute === candidate || attribute.endsWith(` ${candidate}`));
		});
		return row ? row.value : "—";
	}

	render(data) {
		this.products = new Map((data.products || []).map((product) => [product.item_code, product]));
		const $grid = this.$root.find(".catalogue-grid").empty();
		const price_context = data.customer
			? __("Retailer Pricing: {0}", [data.customer])
			: __("Generic Catalog Pricing");

		this.$root.find(".catalogue-status").html(
			data.products.length
				? `<span>${this.escape(price_context)}</span> · <span>${__("Price List")}: <strong>${this.escape(data.price_list)}</strong></span> · <span>${__("Showing {0} styles", [data.products.length])}</span>`
				: `<div class="catalogue-empty frappe-card"><p class="text-muted">${__("No matching apparel styles found. Try clearing filters or changing your search.")}</p></div>`
		);

		data.products.forEach((product) => $grid.append(this.product_card(product)));

		const page = data.pagination.page;
		this.$root.find(".catalogue-pagination").html(`
			<button class="btn btn-default btn-sm" data-page="${page - 1}" ${page === 1 ? "disabled" : ""}>${__("Previous")}</button>
			<span class="text-muted">${__("Page {0}", [page])}</span>
			<button class="btn btn-default btn-sm" data-page="${page + 1}" ${data.pagination.has_more ? "" : "disabled"}>${__("Next")}</button>
		`);
		this.render_selection();
	}

	open_gallery(product) {
		if (!product || !product.images?.length) return;
		const dialog = new frappe.ui.Dialog({ title: product.item_name, size: "extra-large" });
		const slides = product.images
			.map(
				(row, index) => `<figure class="catalogue-gallery-slide ${index ? "hidden" : ""}" data-gallery-index="${index}">
					<img src="${this.escape(row.image)}" alt="${this.escape(row.caption || product.item_name)}">
					${row.caption ? `<figcaption>${this.escape(row.caption)}</figcaption>` : ""}
				</figure>`
			)
			.join("");
		dialog.$body.html(`
			<div class="catalogue-gallery">${slides}</div>
			<div class="catalogue-gallery-controls">
				<button class="btn btn-default btn-sm gallery-prev">${__("Previous")}</button>
				<span class="gallery-count text-muted">1 / ${product.images.length}</span>
				<button class="btn btn-default btn-sm gallery-next">${__("Next")}</button>
			</div>
		`);
		let index = 0;
		const show = (next) => {
			index = (next + product.images.length) % product.images.length;
			dialog.$body.find(".catalogue-gallery-slide").addClass("hidden").filter(`[data-gallery-index="${index}"]`).removeClass("hidden");
			dialog.$body.find(".gallery-count").text(`${index + 1} / ${product.images.length}`);
		};
		dialog.$body.on("click", ".gallery-prev", () => show(index - 1));
		dialog.$body.on("click", ".gallery-next", () => show(index + 1));
		dialog.show();
	}

	render_selection() {
		const rows = [...this.selection.values()];
		const $bar = this.$root.find(".catalogue-selection");
		if (!rows.length) {
			$bar.addClass("hidden").empty();
			return;
		}

		const units = rows.reduce((total, row) => total + row.quantity, 0);
		const totals = rows.reduce((result, row) => {
			result[row.currency] = (result[row.currency] || 0) + row.quantity * row.rate;
			return result;
		}, {});
		const money = Object.entries(totals)
			.map(([currency, total]) => format_currency(total, currency))
			.join(" · ");

		let exposure_warning = "";
		if (this.customer_exposure) {
			const exp = this.customer_exposure;
			const first_total = Object.values(totals)[0] || 0;
			let over_by = 0;
			if (exp.reduce_by > 0 && exp.exceeds_limit) {
				over_by = exp.reduce_by;
			} else if (exp.approved_limit > 0 && exp.available_exposure !== null) {
				over_by = Math.max(0, first_total - exp.available_exposure);
			}
			if (over_by > 0) {
				exposure_warning = `<span class="indicator-pill red">${__("Over credit limit — reduce order by {0}", [format_currency(over_by, exp.currency)])}</span>`;
			}
		}

		$bar.html(`
			<div class="selection-summary">
				<span class="indicator-pill blue">${__("{0} variants", [rows.length])}</span>
				<strong>${__("{0} units", [units])}</strong>
				${money ? `<span class="selection-total">${money}</span>` : ""}
				${exposure_warning}
			</div>
			<div class="catalogue-selection-actions">
				<button class="btn btn-default btn-sm clear-selection">${__("Clear")}</button>
				<button class="btn btn-primary btn-sm create-sales-order" ${this.state.customer ? "" : "disabled"}>
					${this.state.customer ? __("Review & Create Order") : __("Select Store First")}
				</button>
			</div>
		`).removeClass("hidden");
	}

	review_and_create_order() {
		if (!this.state.customer || !this.selection.size) return;
		const rows = [...this.selection.values()];
		const retailer = this.retailers.find((r) => r.name === this.state.customer);
		const store_label = retailer ? `${retailer.customer_name || retailer.name}` : this.state.customer;

		const line_rows = rows
			.map(
				(r) => `<tr>
					<td><strong>${this.escape(r.item_name)}</strong><br><small class="text-muted">${this.escape(r.item_code)}</small></td>
					<td>${this.escape(r.size || "—")}</td>
					<td class="text-right">${format_number(r.quantity)}</td>
					<td class="text-right">${format_currency(r.rate, r.currency)}</td>
					<td class="text-right bold">${format_currency(r.quantity * r.rate, r.currency)}</td>
				</tr>`
			)
			.join("");

		const total_units = rows.reduce((s, r) => s + r.quantity, 0);
		const currency = rows[0]?.currency || "INR";
		const grand_total = rows.reduce((s, r) => s + r.quantity * r.rate, 0);

		let limit_alert = "";
		if (this.customer_exposure) {
			const exp = this.customer_exposure;
			let over_by = 0;
			if (exp.reduce_by > 0 && exp.exceeds_limit) {
				over_by = exp.reduce_by;
			} else if (exp.approved_limit > 0 && exp.available_exposure !== null) {
				over_by = Math.max(0, grand_total - exp.available_exposure);
			}
			if (over_by > 0) {
				limit_alert = `<div class="alert alert-warning mb-3">${__("This order exceeds the store's credit limit. Please reduce the order amount by <strong>{0}</strong>.", [format_currency(over_by, exp.currency || currency)])}</div>`;
			}
		}

		const dialog = new frappe.ui.Dialog({
			title: __("Review Draft Order — {0}", [this.escape(store_label)]),
			size: "large",
			fields: [
				{
					fieldname: "delivery_date",
					fieldtype: "Date",
					label: __("Requested Delivery Date"),
					default: frappe.datetime.add_days(frappe.datetime.now_date(), 7),
					reqd: 1,
				},
				{
					fieldname: "cart_preview",
					fieldtype: "HTML",
					options: `
						<div class="mt-3">
							${limit_alert}
							<table class="table table-bordered table-sm">
								<thead>
									<tr>
										<th>${__("Style / SKU")}</th>
										<th>${__("Size")}</th>
										<th class="text-right">${__("Qty")}</th>
										<th class="text-right">${__("Rate")}</th>
										<th class="text-right">${__("Line Total")}</th>
									</tr>
								</thead>
								<tbody>${line_rows}</tbody>
								<tfoot>
									<tr>
										<th colspan="2">${__("Total")}</th>
										<th class="text-right">${format_number(total_units)}</th>
										<th></th>
										<th class="text-right">${format_currency(grand_total, currency)}</th>
									</tr>
								</tfoot>
							</table>
						</div>
					`,
				},
			],
			primary_action_label: __("Create Draft Order"),
			primary_action: async (values) => {
				this.order_request_id ||= frappe.utils.get_random(40);
				const items = rows.map((r) => ({ item_code: r.item_code, qty: r.quantity }));
				const { message } = await frappe.call({
					method: "sales_erp.ordering.create_draft_sales_order",
					type: "POST",
					args: {
						customer: this.state.customer,
						items: JSON.stringify(items),
						request_id: this.order_request_id,
						delivery_date: values.delivery_date,
					},
					freeze: true,
					freeze_message: __("Creating draft Sales Order…"),
				});
				dialog.hide();
				this.selection.clear();
				this.order_request_id = null;
				this.$root.find(".variant-qty").val("");
				this.$root.find("tr.variant-row-selected").removeClass("variant-row-selected");
				this.$root.find(".variant-line-total").text("—");
				this.render_selection();
				frappe.show_alert({ message: __("Draft Sales Order {0} created", [message.name]), indicator: "green" });
				frappe.set_route("Form", "Sales Order", message.name);
			},
		});
		dialog.show();
	}

	product_card(product) {
		const primaryImage = product.image || (product.images && product.images[0] && product.images[0].image);
		const image = primaryImage
			? `<button type="button" class="catalogue-photo-trigger catalogue-image-trigger" data-item-code="${this.escape(product.item_code)}" aria-label="${__("View photos for {0}", [this.escape(product.item_name)])}">
					<img src="${this.escape(primaryImage)}" alt="">
					${product.images?.length ? `<span class="photo-count-badge">${product.images.length}</span>` : ""}
			   </button>`
			: `<div class="catalogue-image-placeholder">${frappe.utils.icon("image", "lg")}</div>`;

		const rows = (product.variants || [])
			.map((variant) => {
				const size = this.attribute(variant, ["size"]);
				const saved = this.selection.get(variant.item_code);
				const qty = saved ? saved.quantity : "";
				const line_total = saved ? format_currency(saved.quantity * (variant.price || 0), variant.currency) : "—";
				return `
				<tr class="${saved ? "variant-row-selected" : ""}">
					<td>
						<div class="variant-size-cell">
							<strong>${this.escape(size)}</strong>
							<small class="text-muted">${this.escape(variant.item_code)}</small>
						</div>
					</td>
					<td class="text-right">
						${variant.price == null ? `<span class="text-muted">${__("Not priced")}</span>` : `<span class="variant-price">${format_currency(variant.price, variant.currency)}</span>`}
					</td>
					<td>
						<span class="indicator-pill ${variant.available ? "green" : "gray"}">
							${Number.isInteger(Number(variant.actual_qty)) ? Number(variant.actual_qty) : format_number(variant.actual_qty)} ${this.escape(variant.uom)}
						</span>
					</td>
					<td>
						<div class="qty-stepper">
							<button type="button" class="btn btn-default btn-xs qty-step-btn" data-delta="-1" ${variant.price == null ? "disabled" : ""}>&minus;</button>
							<input
								class="form-control input-xs variant-qty"
								type="number"
								inputmode="numeric"
								min="0"
								step="1"
								aria-label="${__("Quantity for {0}", [this.escape(variant.item_code)])}"
								data-item-code="${this.escape(variant.item_code)}"
								data-item-name="${this.escape(product.item_name)}"
								data-size="${this.escape(size)}"
								data-rate="${variant.price || 0}"
								data-currency="${this.escape(variant.currency)}"
								value="${qty}"
								${variant.price == null ? "disabled" : ""}
							>
							<button type="button" class="btn btn-default btn-xs qty-step-btn" data-delta="1" ${variant.price == null ? "disabled" : ""}>+</button>
						</div>
					</td>
					<td class="text-right variant-line-total text-muted">${line_total}</td>
				</tr>`;
			})
			.join("");

		const metaValues = (product.metadata || []).map((m) => m.value);
		const chips = [product.style_code, ...metaValues]
			.filter(Boolean)
			.map((value) => `<span class="attr-chip">${this.escape(value)}</span>`)
			.join("");

		return `
			<article class="catalogue-card frappe-card">
				<div class="catalogue-product-head">
					${image}
					<div class="catalogue-product-info">
						<div class="product-title-row">
							<h3>${this.escape(product.item_name)}</h3>
							${product.brand ? `<span class="indicator-pill blue">${this.escape(product.brand)}</span>` : ""}
						</div>
						<div class="product-sub-row text-muted">
							<span>${this.escape(product.item_code)}</span>
							${product.item_group ? `<span>· ${this.escape(product.item_group)}</span>` : ""}
						</div>
						${chips ? `<div class="catalogue-metadata">${chips}</div>` : ""}
					</div>
				</div>
				<div class="catalogue-table-wrap">
					<table class="table table-condensed">
						<thead>
							<tr>
								<th>${__("Size / SKU")}</th>
								<th class="text-right">${__("Rate")}</th>
								<th>${__("Stock")}</th>
								<th class="text-center">${__("Order Qty")}</th>
								<th class="text-right">${__("Total")}</th>
							</tr>
						</thead>
						<tbody>
							${rows || `<tr><td colspan="5" class="text-center text-muted">${__("No enabled variants")}</td></tr>`}
						</tbody>
					</table>
				</div>
			</article>
		`;
	}
}
