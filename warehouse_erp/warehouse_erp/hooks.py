"""Frappe app hooks for warehouse_erp."""

app_name = "warehouse_erp"
app_title = "Warehouse ERP"
app_publisher = "Clothing ERP Contributors"
app_description = "Warehouse fulfillment scanning, pick lists, dispatch, and stock movements"
app_email = "team@clothing-erp.invalid"
app_license = "mit"
app_logo_url = "/assets/warehouse_erp/images/warehouse_erp_logo.svg"
app_home = "/desk/warehouse-home"

required_apps = ["erpnext"]

add_to_apps_screen = [
	{
		"name": "warehouse_erp",
		"logo": "/assets/warehouse_erp/images/warehouse_erp_logo.svg",
		"title": "Warehouse ERP",
		"route": "/desk/warehouse-erp",
		"has_permission": "warehouse_erp.security.has_warehouse_app_access",
		"setup_wizard_text": "Configure warehouse operations and fulfillment.",
	}
]

# Routing
website_route_rules = [
	{"from_route": "/warehouse-erp", "to_route": "clothing"},
	{"from_route": "/warehouse", "to_route": "clothing"},
]

# Lifecycle Installation & Migrations
after_install = "warehouse_erp.install.after_install"
after_migrate = "warehouse_erp.install.after_migrate"

app_include_js = [
	"/assets/warehouse_erp/js/clothing_scanner.js",
	"/assets/warehouse_erp/js/warehouse_ui_helper.js",
	"/assets/warehouse_erp/js/item_quick_preview.js",
]

doctype_js = {
	"Item": ["public/js/item_barcode.js", "public/js/item_warehouse_restrict.js"],
	"Pick List": ["public/js/pick_list.js", "public/js/pt_export.js"],
	"Delivery Note": ["public/js/delivery_note.js", "public/js/barcode_scanner.js", "public/js/pt_export.js", "public/js/in_place_amend.js"],
	"Stock Entry": ["public/js/stock_entry.js", "public/js/barcode_scanner.js", "public/js/pt_export.js", "public/js/in_place_amend.js"],
	"Purchase Receipt": ["public/js/barcode_scanner.js", "public/js/ewaybill_purchase.js", "public/js/in_place_amend.js"],
	"Purchase Order": ["public/js/barcode_scanner.js", "public/js/in_place_amend.js"],
	"Purchase Invoice": ["public/js/barcode_scanner.js", "public/js/ewaybill_purchase.js", "public/js/in_place_amend.js"],
	"Sales Invoice": ["public/js/barcode_scanner.js", "public/js/pt_export.js", "public/js/in_place_amend.js"],
	"Sales Order": ["public/js/pt_export.js", "public/js/in_place_amend.js"],
	"Payment Entry": "public/js/in_place_amend.js",
	"Journal Entry": "public/js/in_place_amend.js",
	"Employee Advance": "public/js/in_place_amend.js",
	"Expense Claim": "public/js/in_place_amend.js",
	"Stock Reconciliation": "public/js/barcode_scanner.js",
}

doctype_list_js = {
	"Barcode Registry": "public/js/barcode_registry_list.js",
	"Purchase Order": "public/js/purchase_list_privacy.js",
	"Purchase Receipt": "public/js/purchase_list_privacy.js",
}

extend_bootinfo = "warehouse_erp.boot.restrict_warehouse_app_visibility"
boot_session = "warehouse_erp.boot.restrict_warehouse_app_visibility"

before_request = ["warehouse_erp.boot.apply_runtime_patches"]

# Document Permission Hooks (Document-level access control)
has_permission = {
	"File": "warehouse_erp.file_security.has_file_permission",
	"Warehouse": "warehouse_erp.security.warehouse_has_permission",
	"Pick List": "warehouse_erp.security.pick_list_has_permission",
	"Delivery Note": "warehouse_erp.security.delivery_note_has_permission",
	"Purchase Receipt": "warehouse_erp.security.purchase_receipt_has_permission",
	"Purchase Order": "warehouse_erp.security.purchase_order_has_permission",
	"Delivery Handoff": "warehouse_erp.security.delivery_handoff_has_permission",
	"Serial and Batch Bundle": "warehouse_erp.security.serial_batch_bundle_has_permission",
}

permission_query_conditions = {
	"Warehouse": "warehouse_erp.security.get_warehouse_conditions",
	"Pick List": "warehouse_erp.security.get_pick_list_conditions",
	"Delivery Note": "warehouse_erp.security.get_delivery_note_conditions",
	"Purchase Receipt": "warehouse_erp.security.get_purchase_receipt_conditions",
	"Purchase Order": "warehouse_erp.security.get_purchase_order_conditions",
	"Delivery Handoff": "warehouse_erp.security.get_delivery_handoff_conditions",
}

doc_events = {
	"Purchase Order": {
		"validate": "warehouse_erp.barcode_purchasing.validate_po_no_duplicate_items",
	},
	"Item": {
		"validate": [
			"warehouse_erp.security.validate_warehouse_item_fields",
			"warehouse_erp.barcode_generator.on_item_validate",
		],
		"after_insert": "warehouse_erp.barcode_generator.on_item_after_insert",
		"on_update": "warehouse_erp.barcode_generator.on_item_update",
		"on_trash": "warehouse_erp.barcode_generator.on_item_trash",
	},
	"Purchase Receipt": {
		"before_validate": "warehouse_erp.barcode_purchasing.populate_pr_rates_from_source",
		"validate": "warehouse_erp.barcode_purchasing.on_purchase_receipt_validate",
		"on_submit": "warehouse_erp.barcode_purchasing.on_purchase_receipt_submit",
	},
	"Purchase Invoice": {
		"on_submit": "warehouse_erp.barcode_purchasing.on_purchase_invoice_submit",
	},
	"Delivery Note": {
		"before_insert": "warehouse_erp.returns.set_return_quarantine_warehouse",
		"on_submit": "warehouse_erp.returns.on_return_delivery_note_submit",
		"on_cancel": "warehouse_erp.returns.sync_sales_order_delivered_qty",
	},
	"Pick List": {
		"before_insert": "warehouse_erp.security.set_pick_list_territory_warehouse",
	},
}
