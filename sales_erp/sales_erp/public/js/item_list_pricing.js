const existingItemList = frappe.listview_settings["Item"] || {};
const prevOnload = existingItemList.onload;

frappe.listview_settings["Item"] = Object.assign({}, existingItemList, {
    onload(listview) {
        if (typeof prevOnload === "function") {
            prevOnload.call(this, listview);
        }
        const canPrice =
            frappe.session.user === "Administrator" ||
            frappe.user.has_role("System Manager") ||
            frappe.user.has_role("Clothing Business Administrator");
        if (!canPrice) return;

        listview.page.add_inner_button(__("Set Template / Item Price"), () => {
            const checked = (listview.get_checked_items() || []).map((d) => d.name);
            const fields = [];
            if (!checked.length) {
                fields.push({
                    fieldname: "item_code",
                    fieldtype: "Link",
                    options: "Item",
                    label: __("Template or Item"),
                    reqd: 1,
                });
            }
            fields.push(
                {
                    fieldname: "rate",
                    fieldtype: "Currency",
                    label: __("Selling Price"),
                    reqd: 1,
                },
                {
                    fieldname: "price_list",
                    fieldtype: "Link",
                    options: "Price List",
                    label: __("Price List"),
                    default: "Standard Selling",
                    get_query: () => ({ filters: { selling: 1, enabled: 1 } }),
                }
            );

            frappe.prompt(
                fields,
                (v) => {
                    const targets = checked.length ? checked : [v.item_code];
                    frappe.call({
                        method: "sales_erp.pricing.set_item_list_template_price",
                        args: {
                            items: targets,
                            rate: v.rate,
                            price_list: v.price_list || "",
                        },
                        freeze: true,
                        callback(r) {
                            const res = r.message || {};
                            frappe.show_alert({
                                message: __("Updated {0} item(s) and {1} variant(s) to {2}", [
                                    (res.updated_items || []).length,
                                    res.updated_variants || 0,
                                    format_currency(res.rate || v.rate),
                                ]),
                                indicator: "green",
                            });
                            listview.refresh();
                        },
                    });
                },
                __("Set Price (Syncs All Variants)"),
                __("Update Price")
            );
        });
    },
});
