"""Frappe app hooks for clothing_metadata."""

app_name = "clothing_metadata"
app_title = "Clothing Metadata"
app_publisher = "Clothing ERP Contributors"
app_description = "Admin-managed Clothing Metadata taxonomy and Item fields for ERPNext"
app_email = "team@clothing-erp.invalid"
app_license = "mit"
app_home = "/desk/clothing-metadata-settings"

required_apps = ["erpnext"]

after_install = "clothing_metadata.install.after_install"
after_migrate = "clothing_metadata.install.after_migrate"

doctype_js = {
	"Item": "public/js/item_clothing_metadata.js",
}

doc_events = {
	"Item": {
		"before_insert": "clothing_metadata.taxonomy.on_item_before_insert",
		"validate": "clothing_metadata.taxonomy.on_item_validate",
	},
}
