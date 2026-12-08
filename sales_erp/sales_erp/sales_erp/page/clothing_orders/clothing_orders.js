frappe.pages["clothing-orders"].on_page_load = () => {
	frappe.set_route("List", "Sales Order");
};

frappe.pages["clothing-orders"].on_page_show = () => {
	frappe.set_route("List", "Sales Order");
};
