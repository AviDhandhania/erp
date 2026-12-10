frappe.pages["gst-compliance-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("GST Compliance Ranking"),
		single_column: true,
	});

	page.set_primary_action(__("Refresh"), () => load_data(), "refresh");
	page.set_secondary_action(__("Settings"), () =>
		frappe.set_route("Form", "GST Intelligence Settings")
	);

	const partyFilter = page.add_field({
		label: __("Party Type"),
		fieldtype: "Select",
		fieldname: "party_type",
		options: "All\nSupplier\nCustomer",
		default: "All",
		change: () => load_data(),
	});
	const gradeFilter = page.add_field({
		label: __("Grade"),
		fieldtype: "Select",
		fieldname: "grade",
		options:
			"\nA - Excellent\nB - Very Good\nC - Good\nD - Average\nE - Poor\nF - Very Poor\nInsufficient Data",
		change: () => load_data(),
	});
	const statusFilter = page.add_field({
		label: __("Reg. Status"),
		fieldtype: "Select",
		fieldname: "reg_status",
		options: "\nActive\nSuspended\nCancelled\nInactive\nUnverified",
		change: () => load_data(),
	});
	const verifFilter = page.add_field({
		label: __("Verification"),
		fieldtype: "Select",
		fieldname: "verif_status",
		options: "\nVerified\nLocally Derived\nUser Entered\nUnavailable\nFailed",
		change: () => load_data(),
	});
	const sortFilter = page.add_field({
		label: __("Sort By"),
		fieldtype: "Select",
		fieldname: "sort_by",
		options: [
			{ label: __("Score (High to Low)"), value: "score_desc" },
			{ label: __("Score (Low to High)"), value: "score_asc" },
			{ label: __("On-Time % (High to Low)"), value: "ontime_desc" },
			{ label: __("On-Time % (Low to High)"), value: "ontime_asc" },
		],
		default: "score_desc",
		change: () => load_data(),
	});

	const $body = $(
		'<div class="gst-compliance-body" style="padding: 15px 20px;"></div>'
	).appendTo(page.main);

	function _grade_color(grade) {
		if (!grade) return "gray";
		if (grade.startsWith("A") || grade.startsWith("B")) return "green";
		if (grade.startsWith("C") || grade.startsWith("D")) return "orange";
		if (grade.startsWith("E") || grade.startsWith("F")) return "red";
		return "gray";
	}

	function _reg_color(st) {
		if (st === "Active") return "green";
		if (st === "Cancelled" || st === "Suspended") return "red";
		return "gray";
	}

	function _verif_color(st) {
		if (st === "Verified") return "blue";
		if (st === "Locally Derived") return "orange";
		if (st === "Failed") return "red";
		return "gray";
	}

	function _kpi_card(label, value, colorClass = "") {
		return `
			<div class="frappe-card" style="padding: 14px 16px;">
				<div class="text-muted" style="font-size: 12px; font-weight: 500; margin-bottom: 6px;">${frappe.utils.escape_html(label)}</div>
				<div class="${colorClass}" style="font-size: 22px; font-weight: 700; line-height: 1.2;">${value}</div>
			</div>
		`;
	}

	function load_data() {
		frappe.call({
			method: "gst_intelligence.api.get_compliance_dashboard_data",
			args: {
				party_type: partyFilter.get_value() || "All",
				grade: gradeFilter.get_value() || "",
				reg_status: statusFilter.get_value() || "",
				verif_status: verifFilter.get_value() || "",
				sort_by: sortFilter.get_value() || "score_desc",
			},
			callback(r) {
				if (!r.message) return;
				const { rows, summary } = r.message;
				const summaryHtml = `
					<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 16px;">
						${_kpi_card(__("Total Tracked"), summary.total)}
						${_kpi_card(__("Active GSTINs"), summary.active, "text-success")}
						${_kpi_card(__("Cancelled / Suspended"), summary.cancelled_or_suspended, "text-danger")}
						${_kpi_card(__("Insufficient History"), summary.insufficient_data, "text-muted")}
					</div>
				`;

				const trs = rows
					.map((row) => {
						const routeType = row.party_type.toLowerCase();
						const partyUrl = `/app/${routeType}/${encodeURIComponent(row.name)}`;
						const profUrl = `/app/gst-business-profile/${encodeURIComponent(row.gstin)}`;
						return `
						<tr>
							<td><span class="indicator-pill gray">${frappe.utils.escape_html(row.party_type)}</span></td>
							<td><a href="${partyUrl}" style="font-weight: 600;">${frappe.utils.escape_html(row.party_name || row.name)}</a></td>
							<td><a href="${profUrl}" style="font-family: monospace;">${frappe.utils.escape_html(row.gstin)}</a></td>
							<td>${frappe.utils.escape_html(row.state_name || "—")}</td>
							<td><span class="indicator-pill ${_reg_color(row.registration_status)}">${frappe.utils.escape_html(row.registration_status)}</span></td>
							<td><span class="indicator-pill ${_verif_color(row.verification_status)}">${frappe.utils.escape_html(row.verification_status)}</span></td>
							<td style="font-weight: 700;">${row.compliance_score.toFixed(1)}</td>
							<td><span class="indicator-pill ${_grade_color(row.compliance_grade)}">${frappe.utils.escape_html(row.compliance_grade)}</span></td>
							<td>${row.on_time_pct.toFixed(1)}% <span class="text-muted">(${row.periods_evaluated}p)</span></td>
						</tr>`;
					})
					.join("");

				const emptyState = `
					<tr>
						<td colspan="9" class="text-center text-muted" style="padding: 36px 16px;">
							${__("No matching Supplier or Customer GSTIN records found.")}
						</td>
					</tr>
				`;

				$body.html(`
					${summaryHtml}
					<div class="frappe-card" style="padding: 0; overflow: hidden;">
						<div class="table-responsive">
							<table class="table table-hover" style="margin-bottom: 0; font-size: 13px;">
								<thead style="background: var(--subtle-fg);">
									<tr>
										<th>${__("Type")}</th>
										<th>${__("Business")}</th>
										<th>${__("GSTIN")}</th>
										<th>${__("State")}</th>
										<th>${__("Reg. Status")}</th>
										<th>${__("Verification")}</th>
										<th>${__("Score")}</th>
										<th>${__("Grade")}</th>
										<th>${__("On-Time %")}</th>
									</tr>
								</thead>
								<tbody>${trs || emptyState}</tbody>
							</table>
						</div>
					</div>
				`);
			},
		});
	}

	load_data();
};
