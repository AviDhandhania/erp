frappe.pages["quality-home"].on_page_load = function (wrapper) {
    frappe.ui.make_app_page({
        parent: wrapper,
        title: __("Home"),
        single_column: true,
    });

    const $body = $(wrapper).find(".layout-main-section");
    $body.html(`<div id="ql-home-root" style="padding: 16px 20px 24px 20px;"></div>`);
    _load_quality_home($body);
};

frappe.pages["quality-home"].on_page_show = function (wrapper) {
    _load_quality_home($(wrapper).find(".layout-main-section"));
};

function _load_quality_home($body) {
    frappe.call({
        method: "quality_erp.home_api.get_quality_home_data",
        callback(r) {
            const d = r.message || {};
            const k = d.kpis || {};
            const c = d.charts || {};

            let cards = [
                { label: "Pending Supplier Inspections", val: cint(k.pending_sqi), sub: "Awaiting review" },
                { label: "Return Quarantine Open", val: cint(k.pending_quarantine), sub: "Pending inspection" },
                { label: "Approved (30 Days)", val: cint(k.approved_30d), sub: "Passed inspections" },
                { label: "Rejected / Hold (30 Days)", val: cint(k.rejected_30d), sub: "Failed inspections" },
            ];
            if (d.role_key !== "inspector") {
                cards.push({ label: "Active Quality Cycles", val: cint(k.active_cycles), sub: "In progress" });
                cards.push({ label: "Open Quality Claims", val: cint(k.open_claims), sub: "Unresolved" });
                cards.push({ label: "30-Day Pass Rate", val: `${flt(k.pass_rate).toFixed(1)}%`, sub: "Approved vs rejected" });
            }

            $body.find("#ql-home-root").html(`
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(360px, 1fr)); gap:16px; margin-bottom:16px;">
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">14-Day Inspection Activity</div>
                        <div id="ql-chart-trend"></div>
                    </div>
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">Inspections by Status (30 Days)</div>
                        <div id="ql-chart-status"></div>
                    </div>
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:16px;">
                    ${cards.map((card) => `
                        <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:16px 18px;">
                            <div style="font-size:12px; color:#6b7280; margin-bottom:6px;">${frappe.utils.escape_html(card.label)}</div>
                            <div style="font-size:22px; font-weight:700; color:#111827; line-height:1.25;">${card.val}</div>
                            <div style="font-size:11px; color:#6b7280; margin-top:6px;">${frappe.utils.escape_html(card.sub)}</div>
                        </div>
                    `).join("")}
                </div>
            `);

            if (c.labels && c.labels.length) {
                new frappe.Chart("#ql-chart-trend", {
                    data: { labels: c.labels, datasets: [{ name: "Inspections", values: c.inspection_counts }] },
                    type: "bar",
                    height: 240,
                    colors: ["#0070f3"],
                    axisOptions: { xAxisMode: "tick", xIsSeries: true, shortenYAxisNumbers: 1 },
                    barOptions: { spaceRatio: 0.45 },
                });
            }
            if (c.status_labels && c.status_labels.length) {
                new frappe.Chart("#ql-chart-status", {
                    data: { labels: c.status_labels, datasets: [{ name: "Inspections", values: c.status_values }] },
                    type: "bar",
                    height: 240,
                    colors: ["#10b981"],
                    axisOptions: { shortenYAxisNumbers: 1 },
                    barOptions: { spaceRatio: 0.5 },
                });
            }
        },
    });
}
