frappe.pages["warehouse-home"].on_page_load = function (wrapper) {
    frappe.ui.make_app_page({
        parent: wrapper,
        title: __("Home"),
        single_column: true,
    });

    const $body = $(wrapper).find(".layout-main-section");
    $body.html(`<div id="wh-home-root" style="padding: 16px 20px 24px 20px;"></div>`);
    _load_warehouse_home($body);
};

frappe.pages["warehouse-home"].on_page_show = function (wrapper) {
    _load_warehouse_home($(wrapper).find(".layout-main-section"));
};

function _load_warehouse_home($body) {
    frappe.call({
        method: "warehouse_erp.home_api.get_warehouse_home_data",
        callback(r) {
            const d = r.message || {};
            const k = d.kpis || {};
            const c = d.charts || {};

            const cards = [
                { label: "Orders to Fulfill", val: cint(k.fulfillment_orders), sub: "Pending dispatch" },
                { label: "Draft Pick Lists", val: cint(k.open_pick_lists), sub: "Awaiting picking" },
                { label: "Draft Delivery Notes", val: cint(k.draft_delivery_notes), sub: "Ready to submit" },
                { label: "Pending Delivery Handoffs", val: cint(k.pending_handoffs), sub: "In transit / pending" },
                { label: "Return Quarantine Open", val: cint(k.pending_quarantine), sub: "Pending inspection" },
                { label: "Stock On Hand (Pieces)", val: cint(k.total_stock_qty), sub: d.is_admin ? "All warehouses" : "Assigned warehouses" },
                { label: "Active Barcodes", val: cint(k.total_barcodes), sub: "Registered SKUs" },
                { label: "Labels Printed Today", val: cint(k.printed_today), sub: "45x60mm & tags" },
            ];
            if (d.is_admin) {
                cards[5] = { label: "Total Stock Value", val: format_currency(k.total_stock_val || 0), sub: `${cint(k.total_stock_qty)} pieces on hand` };
            }

            $body.find("#wh-home-root").html(`
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(360px, 1fr)); gap:16px; margin-bottom:16px;">
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">14-Day Dispatches</div>
                        <div id="wh-chart-dispatch"></div>
                    </div>
                    <div style="background:#fff; border:1px solid #e5e7eb; border-radius:10px; padding:18px 20px;">
                        <div style="font-size:14px; font-weight:600; color:#111827; margin-bottom:10px;">Current Stock by Warehouse (Pieces)</div>
                        <div id="wh-chart-stock"></div>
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
                <div id="wh-reminders-box" style="margin-top:20px;"></div>
            `);

            const reminders = d.reminders || [];
            const remBox = $body.find("#wh-reminders-box");
            if (reminders.length) {
                const e = frappe.utils.escape_html;
                remBox.html(`
                    <div class="frappe-card" style="padding:16px; border:1px solid #e5e7eb; border-radius:10px; background:#fff;">
                        <div style="font-weight:600; font-size:14px; margin-bottom:10px;">${__("Warehouse Reminders & Incoming Deliveries")}</div>
                        <div style="display:flex; flex-direction:column; gap:8px;">
                            ${reminders.map((rem, idx) => `
                                <div class="wh-rem-row" data-idx="${idx}" style="display:flex; justify-content:space-between; align-items:center; padding:10px 12px; border:1px solid #f3f4f6; border-radius:8px; cursor:pointer; background:#f9fafb;">
                                    <div>
                                        <div style="font-weight:600; font-size:13px;">${e(rem.title)}</div>
                                        <div style="font-size:11px; color:#6b7280; margin-top:2px;">${e(rem.subtitle)}</div>
                                    </div>
                                    <span class="indicator-pill ${e(rem.color || "blue")}">${e(rem.badge)}</span>
                                </div>
                            `).join("")}
                        </div>
                    </div>
                `);
                remBox.find(".wh-rem-row").on("click", function () {
                    const rem = reminders[Number($(this).data("idx"))];
                    if (rem && rem.route) frappe.set_route(...rem.route);
                });
            }

            if (c.labels && c.labels.length) {
                new frappe.Chart("#wh-chart-dispatch", {
                    data: { labels: c.labels, datasets: [{ name: "Dispatches", values: c.dispatch_counts }] },
                    type: "bar",
                    height: 240,
                    colors: ["#10b981"],
                    axisOptions: { xAxisMode: "tick", xIsSeries: true, shortenYAxisNumbers: 1 },
                    barOptions: { spaceRatio: 0.45 },
                });
            }
            if (c.wh_labels && c.wh_labels.length) {
                new frappe.Chart("#wh-chart-stock", {
                    data: { labels: c.wh_labels, datasets: [{ name: "Pieces", values: c.wh_qtys }] },
                    type: "bar",
                    height: 240,
                    colors: ["#0070f3"],
                    axisOptions: { shortenYAxisNumbers: 1 },
                    barOptions: { spaceRatio: 0.5 },
                });
            }
        },
    });
}
