"""Dashboard statistics tests. Synthetic aggregates only."""
import importlib.util
import json
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).parents[1] / "ecommerce_management"


def load_dashboard(frappe):
    package = ModuleType("ecommerce_management")
    package.__path__ = []
    clearance = ModuleType("ecommerce_management.clearance")
    clearance.map_status = lambda raw: {
        "delivered": "Delivered", "return submitted": "Return Submitted",
        "moved to origin branch": "Moved to Origin Branch",
        "in transit": "In Transit", "booked": "Booked",
    }.get(" ".join(str(raw or "").split()).casefold(),
          " ".join(str(raw or "").split()))
    review = ModuleType("ecommerce_management.review")
    review.money = lambda value: Decimal(str(value or 0)).quantize(
        Decimal("0.01"))
    utils = NS(getdate=lambda value: value if isinstance(value, date)
               else date.fromisoformat(str(value)[:10]),
               nowdate=lambda: "2026-12-30")
    spec = importlib.util.spec_from_file_location(
        "ecommerce_management.dashboard", ROOT / "dashboard.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"frappe": frappe, "frappe.utils": utils,
             "ecommerce_management": package,
             "ecommerce_management.clearance": clearance,
             "ecommerce_management.review": review}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def fake_frappe():
    frappe = MagicMock()
    frappe.whitelist.side_effect = lambda **kw: lambda fn: fn
    frappe.throw.side_effect = lambda message: (_ for _ in ()).throw(
        ValueError(message))
    return frappe


def row(status, terms="Credit", settled=0, count=1, cod=0, fee=0,
        deducted=0, week=0, month=0, returned=0):
    return dict(status=status, terms=terms, settled=settled, count=count,
                cod=cod, fee=fee, deducted=deducted, count_week=week,
                count_month=month, return_received=returned)


class SummarizeTest(unittest.TestCase):
    def setUp(self):
        self.api = load_dashboard(fake_frappe())

    def test_kpis_exclude_settled_and_paid_terms(self):
        kpi = self.api.summarize_shipments([
            row("Delivered", count=3, cod="6900", fee="750", week=2, month=3),
            row("Delivered", settled=1, count=51, cod="86708", fee="14000",
                deducted="14000"),
            row("Return Submitted", count=18, fee="5147.53", deducted="1000"),
            row("In Transit", count=2, cod="2000", fee="500"),
            row("Delivered", terms="Paid at booking", count=1, cod="0",
                fee="250"),
        ])
        self.assertEqual(kpi["cod_to_receive"], Decimal("6900.00"))
        self.assertEqual(kpi["cod_to_receive_count"], 3)
        self.assertEqual(kpi["charges_open"],
                         Decimal("750") + Decimal("4147.53") + Decimal("500"))
        self.assertEqual(kpi["returns_open_count"], 18)
        self.assertEqual(kpi["returns_open_charges"], Decimal("4147.53"))
        self.assertEqual(kpi["in_transit_count"], 2)
        self.assertEqual(kpi["delivered_week"], 2)
        self.assertEqual(kpi["by_status"][0],
                         {"status": "Delivered", "count": 55})

    def test_empty_state_is_zeros(self):
        kpi = self.api.summarize_shipments([])
        self.assertEqual(kpi["cod_to_receive"], Decimal(0))
        self.assertEqual(kpi["by_status"], [])
        settle = self.api.summarize_settlements([])
        self.assertEqual(settle["draft_count"], 0)

    def test_settlements_month_and_drafts(self):
        settle = self.api.summarize_settlements([
            dict(docstatus=0, count=2),
            dict(docstatus=1, count=9, gross_month="86708",
                 received_month="60000", count_month=4),
        ])
        self.assertEqual(settle["draft_count"], 2)
        self.assertEqual(settle["collected_month_gross"], Decimal("86708.00"))
        self.assertEqual(settle["collected_month_count"], 4)

    def test_trend_buckets_monday_weeks(self):
        # 2026-12-30 is a Wednesday; current week starts Mon 2026-12-28.
        series = self.api.trend(
            [dict(day="2026-12-29", status="Delivered", count=3),
             dict(day="2026-12-28", status="Return Submitted", count=1),
             dict(day="2026-11-10", status="Delivered", count=5),
             dict(day="2026-10-01", status="Delivered", count=99)],
            [dict(day="2026-12-30", gross="6900")],
            date(2026, 12, 30))
        self.assertEqual(len(series), 8)
        self.assertEqual(series[-1]["week_start"], "2026-12-28")
        self.assertEqual(series[-1]["delivered"], 3)
        self.assertEqual(series[-1]["returns"], 1)
        self.assertEqual(series[-1]["collected"], Decimal("6900.00"))
        self.assertEqual(sum(w["delivered"] for w in series), 8)

    def test_clearance_and_exceptions_parsing(self):
        summary = json.dumps({
            "totals": {"cod_open": "6900.00", "charges_open": "9233.02",
                       "return_charges_open": "5147.53",
                       "cod_cleared": "86708.00"},
            "counts": {"delivered_not_cleared": 3,
                       "return_charges_open": 18},
            "cutover_date": "2027-01-03"})
        opening = self.api.clearance_opening(summary)
        self.assertEqual(opening["cod_open"], Decimal("6900.00"))
        self.assertEqual(opening["cutover_date"], "2027-01-03")
        self.assertIsNone(self.api.clearance_opening("not json"))
        self.assertIsNone(self.api.clearance_opening(""))
        counts = self.api.exception_counts(
            "CN-1 | Delivered | - | unmatched · no shipment\n"
            "CN-2 | Delivered | - | fee\n")
        self.assertEqual(counts, {"total": 2, "missing_invoice": 1})
        # Matched invoice with no shipment yet is neither an exception
        # nor a missing invoice (the cleared 83-parcel file reported
        # 83/83 before this); resolved CNs drop out entirely.
        text = ("CN-1 | Delivered | - | unmatched · no shipment\n"
                "CN-2 | Delivered | - | Full CN · ACC-SINV-1 · no shipment\n"
                "CN-3 | Delivered | - | Verify short CN · ACC-SINV-2 · "
                "no shipment\n"
                "CN-4 | Return Submitted | refused | status, fee\n")
        self.assertEqual(self.api.exception_counts(text),
                         {"total": 2, "missing_invoice": 1})
        self.assertEqual(
            self.api.exception_counts(text, resolved_cns=["CN-1", "CN-4"]),
            {"total": 0, "missing_invoice": 0})
        self.assertEqual(self.api.exception_cns(text),
                         ["CN-1", "CN-2", "CN-3", "CN-4"])

    def test_headline_includes_opening_balance(self):
        clearance = dict(cod_open=Decimal("6900"), charges_open=Decimal("9233.02"),
                         return_charges_open=Decimal("5147.53"),
                         delivered_not_cleared=3, return_charges_open_count=18)
        # No live parcels yet: headline is the opening balance alone.
        kpi = self.api.headline_kpis(self.api.summarize_shipments([]),
                                     clearance)
        self.assertEqual(kpi["cod_headline"], Decimal("6900.00"))
        self.assertEqual(kpi["cod_headline_count"], 3)
        self.assertEqual(kpi["charges_headline"], Decimal("9233.02"))
        self.assertEqual(kpi["returns_headline_count"], 18)
        # Live parcels add on top, opening kept separate for labelling.
        live = self.api.summarize_shipments([
            row("Delivered", count=1, cod="1000", fee="250")])
        kpi = self.api.headline_kpis(live, clearance)
        self.assertEqual(kpi["cod_headline"], Decimal("7900.00"))
        self.assertEqual(kpi["cod_opening"], Decimal("6900.00"))
        self.assertEqual(kpi["charges_headline"], Decimal("9483.02"))
        # No clearance run: headline equals live figures.
        kpi = self.api.headline_kpis(live, None)
        self.assertEqual(kpi["cod_headline"], Decimal("1000.00"))
        self.assertEqual(kpi["cod_opening"], Decimal("0.00"))

    def test_setup_hints(self):
        hints = self.api.setup_hints({})
        self.assertEqual(len(hints), 3)
        self.assertEqual(self.api.setup_hints({
            "company": "Co", "customer": "Shopify",
            "shopify_store_url": "x.myshopify.com",
            "enable_cod_posting": 1}), [])


class EndpointTest(unittest.TestCase):
    def test_permission_checked_first(self):
        frappe = fake_frappe()
        frappe.has_permission.side_effect = ValueError("no permission")
        api = load_dashboard(frappe)
        with self.assertRaises(ValueError):
            api.get_dashboard()

    def test_fresh_install_returns_zeros_and_hints(self):
        frappe = fake_frappe()
        frappe.get_single.return_value = NS(
            company=None, customer=None,
            get=lambda field: None)
        api = load_dashboard(frappe)
        result = api.get_dashboard()
        self.assertEqual(result["kpi"]["cod_to_receive"], 0.0)
        self.assertEqual(len(result["trend"]), 8)
        self.assertTrue(result["hints"])
        frappe.db.sql.assert_not_called()


if __name__ == "__main__":
    unittest.main()
