frappe.ui.form.on("Item", {
    refresh(frm) {
        if (!frm.doc.has_variants || frm.is_new()) return;
        const canPrice =
            frappe.session.user === "Administrator" ||
            frappe.user.has_role("System Manager") ||
            frappe.user.has_role("Clothing Business Administrator");
        if (!canPrice) return;

        if (frm.fields_dict.standard_rate) {
            frm.set_df_property(
                "standard_rate",
                "description",
                __("Changing this on a template automatically updates all variants and Standard Selling Item Price.")
            );
        }

        frm.add_custom_button(__("Set Price for All Variants"), () => {
            frappe.prompt(
                [
                    {
                        fieldname: "rate",
                        fieldtype: "Currency",
                        label: __("Selling Price"),
                        default: frm.doc.standard_rate || 0,
                        reqd: 1,
                    },
                    {
                        fieldname: "price_list",
                        fieldtype: "Link",
                        options: "Price List",
                        label: __("Price List"),
                        default: "Standard Selling",
                        get_query: () => ({ filters: { selling: 1, enabled: 1 } }),
                    },
                ],
                (v) => {
                    frappe.call({
                        method: "sales_erp.pricing.set_item_list_template_price",
                        args: {
                            items: [frm.doc.name],
                            rate: v.rate,
                            price_list: v.price_list || "",
                        },
                        freeze: true,
                        callback(r) {
                            const res = r.message || {};
                            frappe.show_alert({
                                message: __("Updated template and {0} variant(s) to {1}", [
                                    res.updated_variants || 0,
                                    format_currency(res.rate || v.rate),
                                ]),
                                indicator: "green",
                            });
                            frm.reload_doc();
                        },
                    });
                },
                __("Set Price for All Variants"),
                __("Apply")
            );
        }, __("Actions"));
    },
});
