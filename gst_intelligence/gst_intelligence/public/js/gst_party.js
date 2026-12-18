frappe.ui.form.on("Supplier", {
	refresh(frm) {
		gst_intelligence_setup_party(frm);
	},
});

frappe.ui.form.on("Customer", {
	refresh(frm) {
		gst_intelligence_setup_party(frm);
	},
});

function gst_intelligence_setup_party(frm) {
	if (frm.doc.gstin && frm.fields_dict.gst_intelligence_summary_html) {
		frappe.call({
			method: "gst_intelligence.api.get_party_gst_summary",
			args: { gstin: frm.doc.gstin },
			callback(r) {
				if (r.message && r.message.profile) {
					frm.fields_dict.gst_intelligence_summary_html.$wrapper.html(
						_build_gst_profile_html(r.message.profile, r.message.score, r.message.filings || [])
					);
				} else {
					frm.fields_dict.gst_intelligence_summary_html.$wrapper.html(
						'<div class="text-muted">Click <b>GST Intelligence → Fetch GST Details</b> to retrieve details.</div>'
					);
				}
			},
		});
	}

	frm.add_custom_button(__("Fetch GST Details"), () => {
		const gstin = (frm.doc.gstin || "").trim().toUpperCase();
		if (!gstin) {
			frappe.prompt(
				[{ fieldname: "gstin", label: __("15-Character GSTIN"), fieldtype: "Data", reqd: 1 }],
				(vals) => _fetch_and_preview_gst(frm, vals.gstin),
				__("Enter GSTIN"),
				__("Fetch")
			);
		} else {
			_fetch_and_preview_gst(frm, gstin);
		}
	}, __("GST Intelligence"));

	if (frm.doc.gstin && !frm.is_new()) {
		frm.add_custom_button(__("Import Filing History (CSV/JSON)"), () => {
			_open_import_dialog(frm.doc.gstin, frm);
		}, __("GST Intelligence"));

		frm.add_custom_button(__("Recalculate Score"), () => {
			frappe.call({
				method: "gst_intelligence.api.recalculate_gst_score",
				args: { gstin: frm.doc.gstin },
				callback(r) {
					if (r.message) {
						frappe.show_alert({
							message: __("Score updated: {0} ({1})", [r.message.total_score, r.message.compliance_grade]),
							indicator: "green",
						});
						frm.reload_doc();
					}
				},
			});
		}, __("GST Intelligence"));
	}
}

function _fetch_and_preview_gst(frm, gstin) {
	const needs_refresh =
		frm.doc.gst_verification_status !== "Verified" ||
		!frm.doc.gst_compliance_grade ||
		frm.doc.gst_compliance_grade === "Insufficient Data";
	frappe.call({
		method: "gst_intelligence.api.fetch_gst_details",
		args: { gstin, force_refresh: needs_refresh ? 1 : 0 },
		freeze: true,
		freeze_message: __("Fetching GSTIN intelligence..."),
		callback(r) {
			if (!r.message) return;
			if (r.message.challenge_required) {
				_open_manual_challenge_dialog(frm, r.message);
				return;
			}
			_show_gst_preview_dialog(frm, r.message);
		},
	});
}

function _open_manual_challenge_dialog(frm, challenge) {
	let submitting = false;
	const imgSrc = challenge.captcha_image || "";
	const imgHtml = imgSrc
		? `<div style="margin-bottom: 12px;"><img src="${frappe.utils.escape_html(imgSrc)}" alt="Verification Challenge" style="max-height: 80px; border: 1px solid #d1d8dd; padding: 4px; background: #fff;" /></div>`
		: `<div class="text-muted" style="margin-bottom: 12px;">Verification challenge image unavailable.</div>`;

	const d = new frappe.ui.Dialog({
		title: __("Solve Manually: Verification Required ({0})", [challenge.gstin]),
		fields: [
			{ fieldtype: "HTML", fieldname: "captcha_box", options: imgHtml },
			{ fieldtype: "HTML", fieldname: "error_box", options: "" },
			{ fieldtype: "Data", fieldname: "captcha_answer", label: __("Enter Verification Code"), reqd: 1 },
		],
		primary_action_label: __("Submit"),
		primary_action(vals) {
			if (submitting) return;
			submitting = true;
			d.get_primary_btn().prop("disabled", true).text(__("Verifying..."));
			d.fields_dict.error_box.$wrapper.html("");

			frappe.call({
				method: "gst_intelligence.api.submit_manual_verification",
				args: {
					gstin: challenge.gstin,
					session_id: challenge.session_id,
					captcha_answer: vals.captcha_answer,
				},
				callback(res) {
					submitting = false;
					d.get_primary_btn().prop("disabled", false).text(__("Submit"));
					if (!res.message) return;
					if (res.message.verified) {
						d.hide();
						_show_gst_preview_dialog(frm, res.message);
						return;
					}
					const err = frappe.utils.escape_html(res.message.error || __("Verification failed."));
					if (res.message.session_expired) {
						d.fields_dict.error_box.$wrapper.html(
							`<div class="alert alert-warning">${err} <a href="#" class="gst-refresh-challenge">${__("Request New Challenge")}</a></div>`
						);
						d.fields_dict.error_box.$wrapper.find(".gst-refresh-challenge").on("click", (e) => {
							e.preventDefault();
							d.hide();
							_fetch_and_preview_gst(frm, challenge.gstin);
						});
					} else {
						d.fields_dict.error_box.$wrapper.html(`<div class="alert alert-danger">${err}</div>`);
						d.set_value("captcha_answer", "");
					}
				},
				error() {
					submitting = false;
					d.get_primary_btn().prop("disabled", false).text(__("Submit"));
				},
			});
		},
	});
	d.show();
}

function _build_gst_profile_html(profile, score, filings = []) {
	const e = (v) => frappe.utils.escape_html(v || "—");
	const sc = score || {};
	const totalScore = sc.total_score !== undefined ? Number(sc.total_score) : Number(profile.latest_compliance_score || 0);
	const grade = sc.compliance_grade || profile.latest_compliance_grade || "Insufficient Data";
	const g1Score = sc.gstr1_score !== undefined ? Number(sc.gstr1_score) : Number(profile.latest_gstr1_score || 0);
	const g3Score = sc.gstr3b_score !== undefined ? Number(sc.gstr3b_score) : Number(profile.latest_gstr3b_score || 0);
	const onTimePct = sc.on_time_filing_pct !== undefined ? Number(sc.on_time_filing_pct) : Number(profile.on_time_filing_pct || 0);

	const gradeColor = grade.startsWith("A") || grade.startsWith("B")
		? "green"
		: grade.startsWith("C") || grade.startsWith("D")
			? "orange"
			: grade.startsWith("E") || grade.startsWith("F")
				? "red"
				: "gray";

	const regColor = profile.registration_status === "Active"
		? "green"
		: (profile.registration_status === "Cancelled" || profile.registration_status === "Suspended")
			? "red"
			: "gray";

	let filingTable = "";
	if (filings.length) {
		const _buildFilingCard = (title, items, scoreLabel) => {
			if (!items.length) return "";
			const rows = items
				.map((f) => {
					const delay = Number(f.days_delayed || 0);
					const stColor = f.status === "Filed"
						? (delay > 0 ? "orange" : "green")
						: (f.status === "Missing" || f.status === "Overdue")
							? "red"
							: "gray";
					const delayBadge = delay > 0
						? `<span class="indicator-pill orange">${delay}d late</span>`
						: `<span class="text-muted">On time</span>`;
					return `<tr>
						<td>${e(f.return_period)}</td>
						<td>${e(f.filing_frequency)}</td>
						<td>${e(f.applicable_due_date)}</td>
						<td>${e(f.actual_filing_date)}</td>
						<td><span class="indicator-pill ${stColor}">${e(f.status)}</span></td>
						<td>${f.status === "Filed" ? delayBadge : "—"}</td>
					</tr>`;
				})
				.join("");
			return `
				<div class="frappe-card" style="padding: 0; overflow: hidden;">
					<div style="padding: 12px 16px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center;">
						<span style="font-weight: 600; font-size: 14px;">${e(title)}</span>
						<span class="text-muted" style="font-size: 12px;">${scoreLabel ? `${e(scoreLabel)} • ` : ""}${items.length} periods</span>
					</div>
					<div style="max-height: 420px; overflow-y: auto;">
						<table class="table table-hover" style="margin-bottom: 0; font-size: 13px;">
							<thead style="position: sticky; top: 0; background: var(--subtle-fg); z-index: 1;">
								<tr>
									<th style="padding: 10px 12px;">Period</th>
									<th style="padding: 10px 12px;">Freq</th>
									<th style="padding: 10px 12px;">Due Date</th>
									<th style="padding: 10px 12px;">Filed On</th>
									<th style="padding: 10px 12px;">Status</th>
									<th style="padding: 10px 12px;">Punctuality</th>
								</tr>
							</thead>
							<tbody>${rows}</tbody>
						</table>
					</div>
				</div>`;
		};

		const gstr1Filings = filings.filter((f) => String(f.return_type || "").toUpperCase().replace(/\s+/g, "") === "GSTR-1" || String(f.return_type || "").toUpperCase() === "GSTR1");
		const gstr3bFilings = filings.filter((f) => String(f.return_type || "").toUpperCase().replace(/\s+/g, "") === "GSTR-3B" || String(f.return_type || "").toUpperCase() === "GSTR3B");
		const otherFilings = filings.filter((f) => !gstr1Filings.includes(f) && !gstr3bFilings.includes(f));

		const gstr1Card = _buildFilingCard("GSTR-1 Filing History", gstr1Filings, `Score: ${g1Score.toFixed(1)}%`);
		const gstr3bCard = _buildFilingCard("GSTR-3B Filing History", gstr3bFilings, `Score: ${g3Score.toFixed(1)}%`);
		const otherCard = _buildFilingCard("Other Return Filings", otherFilings, "");

		filingTable = `
			<div style="margin-top: 16px; display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px;">
				${gstr1Card}
				${gstr3bCard}
				${otherCard}
			</div>`;
	}

	let breakdownHtml = "";
	if (sc.breakdown_json) {
		try {
			const bd = typeof sc.breakdown_json === "string" ? JSON.parse(sc.breakdown_json) : sc.breakdown_json;
			const deds = bd.deductions || [];
			const aff = bd.affected_returns || [];
			if (deds.length || aff.length) {
				breakdownHtml = `
					<div style="margin-top: 10px; padding: 10px 12px; background: var(--subtle-fg); border-radius: 6px; font-size: 12px;">
						<div style="font-weight: 600; margin-bottom: 4px;">Score Reductions & Affected Returns</div>
						${deds.length ? `<ul style="margin: 0 0 6px 18px; padding: 0;">${deds.map((d) => `<li>${e(d)}</li>`).join("")}</ul>` : ""}
						${aff.length ? `<div class="text-muted" style="font-weight: 600; margin-top: 4px;">Late / Missing Returns:</div><ul style="margin: 2px 0 0 18px; padding: 0;">${aff.map((a) => `<li>${e(a)}</li>`).join("")}</ul>` : ""}
					</div>`;
			}
		} catch (err) {}
	}

	return `
		<div style="border: 1px solid var(--border-color); border-radius: 8px; padding: 14px; background: var(--card-bg); margin-bottom: 12px;">
			<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px;">
				<div>
					<div style="font-size: 16px; font-weight: 700;">${e(profile.trade_name || profile.legal_name || profile.gstin)}</div>
					<div class="text-muted" style="font-size: 12px;">Legal Name: ${e(profile.legal_name)} &nbsp;•&nbsp; GSTIN: <b>${e(profile.gstin)}</b> &nbsp;•&nbsp; PAN: <b>${e(profile.pan)}</b></div>
				</div>
				<div style="display: flex; gap: 6px; align-items: center;">
					<span class="indicator-pill ${regColor}">${e(profile.registration_status)}</span>
					<span class="indicator-pill ${gradeColor}"><b>${totalScore.toFixed(1)}/100</b> &nbsp;${e(grade)}</span>
				</div>
			</div>
			<div style="display: grid; grid-template-columns: repeat(4, minmax(110px, 1fr)); gap: 8px; margin-bottom: 10px;">
				<div style="background: var(--subtle-fg); padding: 8px 10px; border-radius: 6px;"><div class="text-muted" style="font-size: 11px;">GSTR-1 Score</div><div style="font-weight: 700; font-size: 14px;">${g1Score.toFixed(1)}%</div></div>
				<div style="background: var(--subtle-fg); padding: 8px 10px; border-radius: 6px;"><div class="text-muted" style="font-size: 11px;">GSTR-3B Score</div><div style="font-weight: 700; font-size: 14px;">${g3Score.toFixed(1)}%</div></div>
				<div style="background: var(--subtle-fg); padding: 8px 10px; border-radius: 6px;"><div class="text-muted" style="font-size: 11px;">On-Time Filing</div><div style="font-weight: 700; font-size: 14px;">${onTimePct.toFixed(1)}%</div></div>
				<div style="background: var(--subtle-fg); padding: 8px 10px; border-radius: 6px;"><div class="text-muted" style="font-size: 11px;">Reg. Date</div><div style="font-weight: 700; font-size: 14px;">${e(profile.registration_date)}</div></div>
			</div>
			${sc.explanation ? `<div class="text-muted" style="font-size: 12px;">${e(sc.explanation)}</div>` : ""}
			${breakdownHtml}
		</div>

		<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; font-size: 12px;">
			<div style="border: 1px solid var(--border-color); border-radius: 6px; padding: 10px;">
				<div><span class="text-muted">Constitution:</span> <b>${e(profile.constitution)}</b></div>
				<div><span class="text-muted">Taxpayer Type:</span> ${e(profile.taxpayer_type)}</div>
				<div><span class="text-muted">e-Invoice:</span> ${e(profile.einvoice_status)}</div>
				<div><span class="text-muted">Source:</span> ${e(profile.verification_status)} (${e(profile.data_source)})</div>
				<div><span class="text-muted">Last Verified:</span> ${e(profile.last_verified_on)}</div>
			</div>
			<div style="border: 1px solid var(--border-color); border-radius: 6px; padding: 10px;">
				<div><span class="text-muted">State:</span> <b>${e(profile.state_name)} (${e(profile.state_code)})</b></div>
				<div><span class="text-muted">Jurisdiction:</span> Centre: ${e(profile.centre_jurisdiction)} | State: ${e(profile.state_jurisdiction)}</div>
				<div><span class="text-muted">Principal Address:</span> ${e(profile.principal_address)}</div>
				${profile.additional_addresses ? `<div><span class="text-muted">Additional:</span> ${e(profile.additional_addresses)}</div>` : ""}
				${profile.nature_of_business ? `<div><span class="text-muted">Activities:</span> ${e(profile.nature_of_business)}</div>` : ""}
			</div>
		</div>
		${filingTable}
	`;
}

function _show_gst_preview_dialog(frm, payload) {
			const { profile, score, existing_supplier, existing_customer } = payload;
			const dup_warn =
				(frm.doctype === "Supplier" && existing_supplier && existing_supplier !== frm.doc.name)
					? `<div class="alert alert-warning">Existing Supplier <b>${frappe.utils.escape_html(existing_supplier)}</b> already uses this GSTIN.</div>`
					: (frm.doctype === "Customer" && existing_customer && existing_customer !== frm.doc.name)
						? `<div class="alert alert-warning">Existing Customer <b>${frappe.utils.escape_html(existing_customer)}</b> already uses this GSTIN.</div>`
						: "";

			const html = `${dup_warn}${_build_gst_profile_html(profile, score, payload.filings || [])}`;

			const d = new frappe.ui.Dialog({
				title: __("GSTIN Preview: {0}", [profile.gstin]),
				size: "large",
				fields: [
					{ fieldtype: "HTML", fieldname: "preview_html", options: html },
					{
						fieldtype: "Check",
						fieldname: "overwrite_existing",
						label: __("Overwrite existing non-empty fields on this form"),
						default: 0,
					},
				],
				primary_action_label: frm.is_new() ? __("Fill Form Fields") : __("Apply & Save"),
				primary_action(vals) {
					d.hide();
					if (frm.is_new()) {
						const name_field = frm.doctype === "Supplier" ? "supplier_name" : "customer_name";
						const chosen_name = profile.trade_name || profile.legal_name;
						if (chosen_name && (vals.overwrite_existing || !frm.doc[name_field])) {
							frm.set_value(name_field, chosen_name);
						}
						frm.set_value("gstin", profile.gstin);
						if (profile.pan && (vals.overwrite_existing || !frm.doc.pan)) {
							frm.set_value("pan", profile.pan);
						}
						frm.set_value("gst_intelligence_profile", profile.gstin);
						frm.set_value("gst_verification_status", profile.verification_status);
						frm.set_value("gst_registration_status", profile.registration_status);
						frm.set_value("custom_gst_legal_name", profile.legal_name || "");
						frm.set_value("custom_gst_trade_name", profile.trade_name || "");
						frm.set_value("gst_compliance_score", score.total_score);
						frm.set_value("gst_compliance_grade", score.compliance_grade);
						frm.set_value("gst_on_time_pct", score.on_time_filing_pct);
						frappe.show_alert({ message: __("GST details populated. Save to persist."), indicator: "green" });
					} else {
						frappe.call({
							method: "gst_intelligence.api.apply_gst_profile_to_party",
							args: {
								doctype: frm.doctype,
								name: frm.doc.name,
								gstin: profile.gstin,
								overwrite_existing: vals.overwrite_existing ? 1 : 0,
							},
							freeze: true,
							callback() {
								frappe.show_alert({ message: __("GST Intelligence applied."), indicator: "green" });
								frm.reload_doc();
							},
						});
					}
				},
			});
			d.show();
}

function _open_import_dialog(gstin, frm) {
	const d = new frappe.ui.Dialog({
		title: __("Import GST Return Filing History"),
		fields: [
			{
				fieldname: "file_format",
				label: __("Format"),
				fieldtype: "Select",
				options: "csv\njson",
				default: "csv",
				reqd: 1,
			},
			{
				fieldname: "content",
				label: __("CSV or JSON Content"),
				fieldtype: "Code",
				description: __("CSV columns: return_type,return_period,filing_frequency,actual_filing_date,extended_due_date,status"),
				reqd: 1,
			},
		],
		primary_action_label: __("Import & Recalculate"),
		primary_action(vals) {
			frappe.call({
				method: "gst_intelligence.api.import_filing_history",
				args: { gstin, content: vals.content, file_format: vals.file_format },
				freeze: true,
				callback(r) {
					d.hide();
					if (r.message) {
						frappe.show_alert({
							message: __("Imported {0} records. New score: {1} ({2})", [
								r.message.imported,
								r.message.score.total_score,
								r.message.score.compliance_grade,
							]),
							indicator: "green",
						});
						frm.reload_doc();
					}
				},
			});
		},
	});
	d.show();
}
