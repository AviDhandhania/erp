frappe.pages["fulfillment-tasks"].on_page_load = () => {
	frappe.set_route("List", "Sales Order", {
		status: ["in", ["To Deliver and Bill", "To Deliver"]],
		docstatus: 1,
	});
};

frappe.pages["fulfillment-tasks"].on_page_show = () => {
	frappe.set_route("List", "Sales Order", {
		status: ["in", ["To Deliver and Bill", "To Deliver"]],
		docstatus: 1,
	});
};
