"""Historical clearance tests. Synthetic parcels only."""
import importlib.util
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).parents[1] / "ecommerce_management"


def load_clearance(frappe):
    spec = importlib.util.spec_from_file_location(
        "ecommerce_management.clearance", ROOT / "clearance.py")
    module = importlib.util.module_from_spec(spec)
    utils = NS(now_datetime=lambda: "2026-12-30 16:00:00")
    with patch.dict(sys.modules, {"frappe": frappe, "frappe.utils": utils}):
        spec.loader.exec_module(module)
    return module


def fake_frappe():
    db = MagicMock()
    db.whitelist.side_effect = lambda **kw: lambda fn: fn
    db.throw.side_effect = lambda message: (_ for _ in ()).throw(ValueError(message))
    return db


def parcel(status, cod, fee, date="12 September 2026"):
    return dict(date=date, shipper="Example Co", status=status,
                cod=Decimal(cod), fee=Decimal(fee), reason=None)


ROWS = {
    "CN-1": parcel("Delivered", "1000", "250"),
    "CN-2": parcel("Delivered", "2000", "300"),
    "CN-3": parcel("Delivered", "0", "240"),
    "CN-4": parcel("Return Submitted", "0", "280"),
    "CN-5": parcel("Return Submitted", "1500", "280"),
    "CN-6": parcel("MOVED to ORIGIN BRANCH", "900", "260"),
    "CN-7": parcel("In Transit", "1200", "260", date="20 December 2026"),
}


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.api = load_clearance(fake_frappe())

    def test_paste_formats_and_dedupe(self):
        self.assertEqual(
            self.api.parse_cleared_cns("CN-1\nCN-2, CN-3;CN-1  CN-4"),
            ["CN-1", "CN-2", "CN-3", "CN-4"])
        self.assertEqual(self.api.parse_cleared_cns([" CN-1 ", "CN-1"]), ["CN-1"])
        self.assertEqual(self.api.parse_cleared_cns(""), [])
        with self.assertRaises(ValueError):
            self.api.parse_cleared_cns("CN-1\nnot a cn!")


class ClassifyTest(unittest.TestCase):
    def setUp(self):
        self.api = load_clearance(fake_frappe())
        self.erp = {
            "CN-1": dict(invoice="INV-1", invoice_outstanding=0,
                         invoice_customer="Shop", shipment="",
                         historical=False),
            "CN-2": dict(invoice="INV-2", invoice_outstanding=2000,
                         invoice_customer="Walk In", other_customer=True,
                         shipment="", historical=False),
        }
        self.result = self.api.classify(
            ROWS, ["CN-1", "CN-4", "CN-UNKNOWN"], self.erp,
            cutover_date="2026-12-01", calculate_tax=True,
            income_rate=2, sales_rate=2)

    def test_classes_and_counts(self):
        classes = {p["cn"]: p["clearance_class"] for p in self.result["parcels"]}
        self.assertEqual(classes, {
            "CN-1": "cleared_delivered",
            "CN-2": "delivered_not_cleared",
            "CN-3": "zero_cod_delivered",
            "CN-4": "return_charges_cleared",
            "CN-5": "return_charges_open",
            "CN-6": "return_charges_open",
            "CN-7": "in_transit_or_other",
        })
        self.assertEqual(self.result["unknown_cleared_cns"], ["CN-UNKNOWN"])
        self.assertEqual(self.result["open_cns"]["delivered_not_cleared"], ["CN-2"])
        self.assertEqual(self.result["open_cns"]["return_charges_open"],
                         ["CN-5", "CN-6"])

    def test_totals_and_withholding_estimate(self):
        totals = self.result["totals"]
        self.assertEqual(totals["cod_cleared"], "1000.00")
        self.assertEqual(totals["cod_open"], "2000.00")
        self.assertEqual(totals["charges_total"], "1870.00")
        self.assertEqual(totals["charges_cleared"], "530.00")
        self.assertEqual(totals["charges_open"], "1340.00")
        self.assertEqual(totals["return_charges_open"], "540.00")
        self.assertEqual(totals["return_charges_cleared"], "280.00")
        self.assertEqual(totals["withholding_income_estimate"], "20.00")
        self.assertEqual(totals["withholding_sales_estimate"], "20.00")

    def test_erp_cross_reference_and_cutover(self):
        by_cn = {p["cn"]: p for p in self.result["parcels"]}
        self.assertEqual(by_cn["CN-1"]["invoice_state"], "paid")
        self.assertEqual(by_cn["CN-2"]["invoice_state"], "open")
        self.assertTrue(by_cn["CN-2"]["other_customer"])
        self.assertEqual(by_cn["CN-3"]["invoice_state"], "missing")
        self.assertFalse(by_cn["CN-1"]["after_cutover"])
        self.assertTrue(by_cn["CN-7"]["after_cutover"])

    def test_csv_has_no_buyer_or_phone(self):
        text = self.api.to_csv(self.result["parcels"])
        self.assertIn("CN-1,2026-09-12,Delivered,1000.00,250.00,"
                      "cleared_delivered,Yes,INV-1,paid,0.00,,No", text)
        self.assertNotIn("buyer", text.casefold())
        self.assertNotIn("phone", text.casefold())


class FakeShipment:
    def __init__(self):
        self.flags = NS()
        self.inserted = False

    def update(self, values):
        self.__dict__.update(values)
        return self

    def insert(self):
        self.inserted = True
        return self


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.db = fake_frappe()
        self.api = load_clearance(self.db)
        self.cfg = NS(company="Example Co", customer="Shop")
        self.doc = NS(name="REV-1")
        result = self.api.classify(ROWS, ["CN-1", "CN-3", "CN-4"], {
            "CN-1": dict(invoice="INV-1", invoice_outstanding=0,
                         invoice_customer="Shop", shipment="",
                         historical=False),
        })
        # A cleared delivered parcel without any ERP invoice.
        result["parcels"].append(dict(
            cn="CN-8", date="2026-09-12", status="Delivered", cod="500.00",
            fee="200.00", clearance_class="cleared_delivered", cleared=True,
            after_cutover=False, invoice="", invoice_state="missing",
            invoice_outstanding="", invoice_customer="", other_customer=False,
            shipment="", historical=False))
        self.api._run = lambda *args: (self.doc, self.cfg, ROWS, result)
        self.sale = NS(name="INV-1", customer="Shop", company="Example Co",
                       docstatus=1, is_return=0, outstanding_amount=0,
                       grand_total=1000, check_permission=lambda *a: None)
        self.db.get_doc.return_value = self.sale
        self.db.db.exists.return_value = False
        self.created = []
        self.db.new_doc.side_effect = lambda doctype: (
            self.created.append(FakeShipment()) or self.created[-1])

    def test_archive_paid_invoice_and_skip_missing(self):
        outcome = self.api.archive_cleared("REV-1", "CN-1")
        self.assertEqual(outcome["counts"],
                         {"archived": 1, "skipped_no_invoice": 1})
        shipment = self.created[0]
        self.assertTrue(shipment.inserted)
        self.assertEqual(shipment.terms, "Historical")
        self.assertEqual(shipment.historical_review, "REV-1")
        self.assertEqual(shipment.invoice, "INV-1")

    def test_archive_idempotent_when_already_historical(self):
        result = self.api.classify(ROWS, ["CN-1"], {
            "CN-1": dict(invoice="INV-1", invoice_outstanding=0,
                         invoice_customer="Shop", shipment="CN-1",
                         historical=True),
        })
        self.api._run = lambda *args: (self.doc, self.cfg, ROWS, result)
        outcome = self.api.archive_cleared("REV-1", "CN-1")
        self.assertEqual(outcome["counts"], {"already_archived": 1})
        self.assertEqual(self.created, [])

    def test_archive_skips_open_and_other_customer_invoices(self):
        self.sale.outstanding_amount = 1000
        outcome = self.api.archive_cleared("REV-1", "CN-1")
        self.assertEqual(outcome["counts"]["skipped_invoice_open"], 1)
        self.sale.outstanding_amount = 0
        self.sale.customer = "Walk In"
        outcome = self.api.archive_cleared("REV-1", "CN-1")
        self.assertEqual(outcome["counts"]["skipped_other_customer"], 1)
        self.assertEqual(self.created, [])


if __name__ == "__main__":
    unittest.main()
