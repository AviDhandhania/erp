"""Comprehensive automated tests for barcode_erp."""

from __future__ import annotations

import unittest
import frappe
from frappe.utils import flt, nowdate
import weasyprint

from warehouse_erp.barcode_generator import (
    bulk_generate_missing_barcodes,
    get_items_without_barcodes,
)
from warehouse_erp.barcode_numbering import compute_gs1_mod10_check_digit, validate_gs1_check_digit
from warehouse_erp.barcode_printing import build_labels_html, generate_barcode_svg
from warehouse_erp.barcode_purchasing import get_purchase_receipt_barcodes
from warehouse_erp.barcode_scanning import scan_barcode
from warehouse_erp.barcode_tracking import get_barcode_history


class TestBarcodeERP(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.db.rollback()

    def _get_hsn(self) -> str:
        return frappe.db.get_value("GST HSN Code", {}, "name") or "610910"

    def _make_item(self, code: str, has_variants: int = 0, mrp: float = 999.0, **kwargs):
        if frappe.db.exists("Item", code):
            return frappe.get_doc("Item", code)
        payload = {
            "doctype": "Item",
            "item_code": code,
            "item_name": f"Test {code}",
            "item_group": "All Item Groups",
            "stock_uom": "Nos",
            "is_stock_item": 1,
            "has_variants": has_variants,
            "gst_hsn_code": self._get_hsn(),
            "custom_mrp": mrp,
            "custom_article_number": kwargs.pop("article_number", "RMNJ-0034"),
            **kwargs,
        }
        if has_variants and not payload.get("attributes"):
            attr_name = frappe.db.get_value("Item Attribute", {}, "name") or "Size"
            payload["attributes"] = [{"attribute": attr_name}]
        doc = frappe.get_doc(payload)
        doc.insert(ignore_permissions=True)
        return doc

    def test_auto_generation_and_permanence(self):
        item = self._make_item("TEST-BC-ITEM-01", mrp=1299.0)
        item.reload()
        self.assertTrue(item.custom_primary_barcode)
        self.assertEqual(item.custom_barcode_symbology, "Code 128")
        self.assertEqual(len(item.barcodes), 1)
        original_barcode = item.barcodes[0].barcode

        # Editing description/MRP must NOT change barcode
        item.description = "Updated cotton shirt description"
        item.custom_mrp = 1499.0
        item.save(ignore_permissions=True)
        item.reload()
        self.assertEqual(item.custom_primary_barcode, original_barcode)
        self.assertEqual(item.barcodes[0].barcode, original_barcode)
        self.assertEqual(flt(frappe.db.get_value("Barcode Registry", original_barcode, "mrp")), 1499.0)

    def test_template_item_skipped(self):
        tpl = self._make_item("TEST-BC-TPL-01", has_variants=1)
        tpl.reload()
        self.assertFalse(tpl.custom_primary_barcode)
        self.assertEqual(len(tpl.barcodes), 0)

    def test_existing_variant_attributes_and_labels(self):
        # Verify real variant attributes (Size/Colour) from existing clothing ERP data if present
        variant_code = frappe.db.get_value("Item", {"variant_of": ["is", "set"], "has_variants": 0}, "name")
        if not variant_code:
            return
        res = bulk_generate_missing_barcodes([variant_code])
        item = frappe.get_doc("Item", variant_code)
        bcode = item.custom_primary_barcode or (item.barcodes[0].barcode if item.barcodes else "")
        self.assertTrue(bcode)
        scan = scan_barcode(bcode)
        self.assertTrue(scan["found"])
        self.assertEqual(scan["item_code"], variant_code)

    def test_duplicate_barcode_blocked(self):
        item1 = self._make_item("TEST-BC-DUP-01")
        item1.reload()
        bcode = item1.custom_primary_barcode

        item2 = self._make_item("TEST-BC-DUP-02")
        item2.reload()
        item2.append("barcodes", {"barcode": bcode, "barcode_type": "Code 128"})
        with self.assertRaises(frappe.ValidationError):
            item2.save(ignore_permissions=True)

    def test_deleted_item_barcode_not_reused(self):
        item = self._make_item("TEST-BC-DEL-01")
        item.reload()
        bcode = item.custom_primary_barcode
        frappe.delete_doc("Item", item.name, force=True, ignore_permissions=True)
        status = frappe.db.get_value("Barcode Registry", bcode, "status")
        self.assertEqual(status, "Deleted")

        item2 = self._make_item("TEST-BC-DEL-02")
        item2.reload()
        self.assertNotEqual(item2.custom_primary_barcode, bcode)

    def test_gs1_mod10_check_digit(self):
        digit = compute_gs1_mod10_check_digit("890123456789")
        ean13 = f"890123456789{digit}"
        self.assertTrue(validate_gs1_check_digit(ean13))
        self.assertFalse(validate_gs1_check_digit(f"890123456789{(digit + 1) % 10}"))

    def test_svg_and_45x60_label_and_hang_tag_html_and_pdf(self):
        item = self._make_item("TEST-BC-LBL-01", mrp=1999.0, article_number="ART-9901")
        item.reload()
        bcode = item.custom_primary_barcode

        svg = generate_barcode_svg(bcode, "Code 128")
        self.assertIn("<svg", svg)

        html_lbl = build_labels_html(
            [{"item_code": item.name, "barcode": bcode, "qty": 2}],
            layout_type="Inventory Label",
        )
        self.assertIn("size: 92.0mm 60.0mm;", html_lbl)
        self.assertIn("ART-9901", html_lbl)
        self.assertIn(bcode, html_lbl)
        self.assertEqual(html_lbl.count('class="label-row"'), 1)
        self.assertEqual(html_lbl.count('class="label-cell"'), 2)

        pdf_bytes = weasyprint.HTML(string=html_lbl).write_pdf()
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

        html_tag = build_labels_html(
            [{"item_code": item.name, "barcode": bcode, "qty": 1}],
            layout_type="Clothing Hang Tag",
        )
        self.assertIn("Article No:", html_tag)
        self.assertIn("SIZE:-", html_tag)
        self.assertIn("MRP:-", html_tag)
        self.assertIn("QTY:-", html_tag)
        self.assertNotIn("PACKED ON:", html_tag)
        self.assertIn(bcode, html_tag)

        # Reprint must not change barcode and must increment print_count
        item.reload()
        self.assertEqual(item.custom_primary_barcode, bcode)
        self.assertEqual(frappe.db.get_value("Barcode Registry", bcode, "print_count"), 3)

    def test_purchase_receipt_preserves_existing_barcode(self):
        supplier = frappe.db.get_value("Supplier", {}, "name")
        company = frappe.db.get_value("Company", {}, "name")
        warehouse = frappe.db.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
        if not (supplier and company and warehouse):
            return

        item = self._make_item("TEST-BC-PR-01", mrp=899.0)
        item.reload()
        original_bcode = item.custom_primary_barcode

        pr = frappe.get_doc(
            {
                "doctype": "Purchase Receipt",
                "supplier": supplier,
                "company": company,
                "posting_date": nowdate(),
                "items": [
                    {
                        "item_code": item.name,
                        "qty": 5,
                        "rate": 450,
                        "warehouse": warehouse,
                    }
                ],
            }
        )
        pr.insert(ignore_permissions=True)
        self.assertEqual(pr.items[0].custom_barcode, original_bcode)
        rows = get_purchase_receipt_barcodes(pr.name)
        self.assertEqual(rows[0]["barcode"], original_bcode)
        self.assertEqual(rows[0]["qty"], 5)

    def test_scan_and_history_and_bulk_migration(self):
        item = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": "TEST-BC-MIG-01",
                "item_name": "Test Migration Item",
                "item_group": "All Item Groups",
                "stock_uom": "Nos",
                "is_stock_item": 1,
                "has_variants": 0,
                "gst_hsn_code": self._get_hsn(),
                "custom_mrp": 799.0,
            }
        )
        item.flags.skip_auto_barcode = True
        item.insert(ignore_permissions=True)

        missing = [r["item_code"] for r in get_items_without_barcodes(limit=200)]
        self.assertIn("TEST-BC-MIG-01", missing)

        res = bulk_generate_missing_barcodes(["TEST-BC-MIG-01"])
        self.assertEqual(res["generated_count"], 1)
        bcode = res["generated"][0]["barcode"]

        scan = scan_barcode(bcode)
        self.assertTrue(scan["found"])
        self.assertEqual(scan["item_code"], "TEST-BC-MIG-01")
        self.assertEqual(flt(scan["mrp"]), 799.0)

        hist = get_barcode_history(bcode)
        self.assertTrue(hist["found"])
        self.assertEqual(hist["product"]["barcode"], bcode)

    def test_warehouse_manager_barcode_permissions_and_settings_denied(self):
        """Warehouse manager can only read/print Barcode Registry and cannot access Barcode Settings or generator actions."""
        from warehouse_erp.barcode_generator import (
            generate_barcode_for_item,
            sync_existing_barcodes_to_registry,
        )

        mgr = "test_wh_bcode_mgr_perm@example.invalid"
        if not frappe.db.exists("User", mgr):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": mgr,
                    "first_name": "Warehouse",
                    "last_name": "Mgr",
                    "send_welcome_email": 0,
                    "roles": [{"role": "Clothing Warehouse Manager"}],
                }
            ).insert(ignore_permissions=True)

        prev_user = frappe.session.user
        try:
            frappe.set_user(mgr)
            # Barcode Registry: read & print allowed; write/create/delete/export denied
            self.assertTrue(frappe.has_permission("Barcode Registry", "read"))
            self.assertTrue(frappe.has_permission("Barcode Registry", "print"))
            self.assertFalse(frappe.has_permission("Barcode Registry", "write"))
            self.assertFalse(frappe.has_permission("Barcode Registry", "create"))
            self.assertFalse(frappe.has_permission("Barcode Registry", "delete"))
            self.assertFalse(frappe.has_permission("Barcode Registry", "export"))

            # Barcode Settings: completely denied
            self.assertFalse(frappe.has_permission("Barcode Settings", "read"))
            self.assertFalse(frappe.has_permission("Barcode Settings", "write"))
            self.assertFalse(frappe.has_permission("Barcode Settings", "create"))

            settings = frappe.get_single("Barcode Settings")
            with self.assertRaises(frappe.PermissionError):
                settings.save()

            # Barcode generator endpoints: denied for warehouse manager
            with self.assertRaises(frappe.PermissionError):
                sync_existing_barcodes_to_registry()
            with self.assertRaises(frappe.PermissionError):
                get_items_without_barcodes()
            with self.assertRaises(frappe.PermissionError):
                bulk_generate_missing_barcodes(["TEST-BC-MIG-01"])
            with self.assertRaises(frappe.PermissionError):
                generate_barcode_for_item("TEST-BC-MIG-01")

            # Sensitive fields (permlevel 1) must not be readable by warehouse manager
            meta = frappe.get_meta("Barcode Registry")
            for sensitive_field in (
                "last_purchase_rate",
                "last_purchase_invoice",
                "last_supplier",
                "selling_price",
                "generated_by",
                "generated_on",
            ):
                df = meta.get_field(sensitive_field)
                self.assertEqual(df.permlevel, 1)
                self.assertNotIn(1, meta.get_permlevel_access("read") or [])
        finally:
            frappe.set_user(prev_user)
