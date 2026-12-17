frappe.pages["sales-home"].on_page_load = function (wrapper) {
    frappe.ui.make_app_page({
        parent: wrapper,
        title: __("Home"),
        single_column: true,
    });

    const $body = $(wrapper).find(".layout-main-section");
    $body.html(`<div id="sales-home-root" style="padding: 16px 20px 24px 20px;"></div>`);
    _load_sales_home($body);
};

frappe.pages["sales-home"].on_page_show = function (wrapper) {
    _load_sales_home($(wrapper).find(".layout-main-section"));
};

function _load_sales_home($body) {
    frappe.call({
        method: "sales_erp.home_api.get_sales_home_data",
        callback(r) {
            const d = r.message || {};
            const k = d.kpis || {};
            const c = d.charts || {};

            let cards = [];
            if (d.role_key === "asm") {
                cards = [
                    { label: "My Open Orders", val: cint(k.open_orders), sub: "Active pipeline" },
                    { label: "My Orders This Month", val: cint(k.month_orders_count), sub: "Current month" },
                    { label: "This Month Order Value", val: format_currency(k.month_orders_value || 0), sub: "Booked value" },
                    { label: "My Assigned Retailers", val: cint(k.retailers_count), sub: "Active retailers" },
                    { label: "Pending Visit Obligations", val: cint(k.pending_visits), sub: "ASM obligations" },
                    { label: "Visits Logged This Month", val: cint(k.month_visits), sub: "Field visits" },
                    { label: "Pending Delivery Follow-Ups", val: cint(k.pending_followups), sub: "Post-delivery" },
                    { label: "Pending Applications", val: cint(k.pending_apps), sub: "Onboarding" },
                ];
            } else if (d.role_key === "rsm") {
                cards = [
                    { label: "Region Open Orders", val: cint(k.open_orders), sub: "Active pipeline" },
                    { label: "Region Orders This Month", val: cint(k.month_orders_count), sub: "Current month" },
                    { label: "This Month Order Value", val: format_currency(k.month_orders_value || 0), sub: "Region value" },
                    { label: "Region Retailers", val: cint(k.retailers_count), sub: "Active accounts" },
                    { label: "Pending RSM Visits", val: cint(k.pending_visits), sub: "RSM obligations" },
                    { label: "Pending Credit Requests", val: cint(k.pending_credit_reqs), sub: "Awaiting review" },
                    { label: "Pending Applications", val: cint(k.pending_apps), sub: "Onboarding" },
                    { label: "Pending Delivery Follow-Ups", val: cint(k.pending_followups), sub: "Post-delivery" },
                ];
            } else {
                cards = [
                    { label: "Open Clothing Orders", val: cint(k.open_orders), sub: "Active pipeline" },
                    { label: "Orders This Month", val: cint(k.month_orders_count), sub: "Current month" },
                    { label: "This Month Order Value", val: format_currency(k.month_orders_value || 0), sub: "Gross booked" },
                    { label: "Sales Invoiced (Month)", val: format_currency(k.invoiced_month || 0), sub: "Submitted invoices" },
                    { label: "Active Retailers", val: cint(k.retailers_count), sub: "Enabled accounts" },
                    { label: "Pending Credit Requests", val: cint(k.pending_credit_reqs), sub: "Awaiting approval" },
                    { label: "Pending Applications", val: cint(k.pending_apps), sub: "Onboarding" },
                    { label: "Pending Delivery Follow-Ups", val: cint(k.pending_followups), sub: "Post-delivery" },
                ];
            }

            $body.find("#sales-home-root").html(`
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(360px, 1fr)); gap:16px; margin-bottom:16px;">
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">14-Day Order Trend</div>
                        <div id="sh-chart-trend"></div>
                    </div>
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">Open Orders by Status</div>
                        <div id="sh-chart-status"></div>
                    </div>
                </div>
                <div style="display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:16px;">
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
                new frappe.Chart("#sh-chart-trend", {
                    data: { labels: c.labels, datasets: [{ name: "Orders", values: c.order_counts }] },
                    type: "bar",
                    height: 240,
                    colors: ["#0070f3"],
                    axisOptions: { xAxisMode: "tick", xIsSeries: true, shortenYAxisNumbers: 1 },
                    barOptions: { spaceRatio: 0.45 },
                });
            }
            if (c.status_labels && c.status_labels.length) {
                new frappe.Chart("#sh-chart-status", {
                    data: { labels: c.status_labels, datasets: [{ name: "Orders", values: c.status_values }] },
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
