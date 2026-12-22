"""Single-site entry points for IP access without trusting an incoming site header."""
import os
from frappe.app import application as frappe_application, application_with_statics

try:
    import sales_erp
    import warehouse_erp
    import quality_erp
except Exception:
    pass


def _single_site(handler):
    import frappe.app

    site = os.environ.get("FRAPPE_SITE", "clothing.local")
    frappe.app._site = site

    def application(environ, start_response):
        environ["HTTP_X_FRAPPE_SITE_NAME"] = site
        return handler(environ, start_response)
    return application


application = _single_site(frappe_application)


def create_development_application():
    return _single_site(application_with_statics())
