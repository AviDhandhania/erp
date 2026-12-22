"""Frappe app hooks for gst_intelligence."""

app_name = "gst_intelligence"
app_title = "GST Intelligence"
app_publisher = "Clothing ERP Contributors"
app_description = "GSTIN intelligence, verification, return filing history, and compliance ranking"
app_email = "team@clothing-erp.invalid"
app_license = "mit"
app_home = "/desk/gst-intelligence"

required_apps = ["erpnext"]

after_install = "gst_intelligence.install.after_install"
after_migrate = "gst_intelligence.install.after_migrate"

doctype_js = {
	"Supplier": "public/js/gst_party.js",
	"Customer": "public/js/gst_party.js",
}

doctype_list_js = {
	"GST HSN Code": "public/js/gst_hsn_code_list.js",
}

doc_events = {
	"Supplier": {
		"validate": "gst_intelligence.api.on_party_validate",
	},
	"Customer": {
		"validate": "gst_intelligence.api.on_party_validate",
	},
	"Sales Order": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
	"Delivery Note": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
	"Sales Invoice": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
	"Purchase Order": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
	"Purchase Receipt": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
	"Purchase Invoice": {
		"validate": "gst_intelligence.api.sync_transaction_party_gst_names",
	},
}

scheduler_events = {
	"daily": [
		"gst_intelligence.tasks.refresh_stale_profiles_and_scores",
	],
}
