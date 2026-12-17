frappe.pages["barcode-management"].on_page_load = () => {
	setTimeout(() => frappe.set_route("List", "Barcode Registry"), 0);
};

frappe.pages["barcode-management"].on_page_show = () => {
	setTimeout(() => frappe.set_route("List", "Barcode Registry"), 0);
};
