"""Pre-cutover old Shopify order marking and import guard tests."""
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).parents[1] / "ecommerce_management"


def load_orders(frappe, fetch_order=None):
    package = ModuleType("ecommerce_management")
    package.__path__ = []
    bundles = ModuleType("ecommerce_management.bundles")
    bundles.expand = lambda *a: []
    shopify = ModuleType("ecommerce_management.shopify")
    shopify.access_token = lambda *a: "token"
    shopify.fetch_orders = lambda *a, **k: []
    shopify.fetch_order = fetch_order or (lambda *a: None)
    utils = NS(add_days=lambda d, n: d, nowdate=lambda: "2026-12-30")
    spec = importlib.util.spec_from_file_location(
        "ecommerce_management.orders", ROOT / "orders.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"frappe": frappe, "frappe.utils": utils,
             "ecommerce_management": package,
             "ecommerce_management.bundles": bundles,
             "ecommerce_management.shopify": shopify}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def fake_frappe():
    frappe = MagicMock()
    frappe.whitelist.side_effect = lambda **kw: lambda fn: fn
    frappe.throw.side_effect = lambda message: (_ for _ in ()).throw(
        ValueError(message))
    frappe.parse_json.side_effect = lambda value: __import__("json").loads(value)
    return frappe


def settings(cutover=None):
    values = {"shopify_store_url": "store.myshopify.com",
              "shopify_cutover_date": cutover,
              "shopify_client_id": None, "shopify_api_version": None}
    return NS(company="Co", customer="Shopify",
              shopify_store_url="store.myshopify.com",
              get=lambda field: values.get(field))


class CutoverTest(unittest.TestCase):
    def test_classification_boundary(self):
        api = load_orders(fake_frappe())
        self.assertTrue(api.is_old_order(
            {"created_at": "2026-12-01T10:00:00+05:00"}, "2027-01-03"))
        self.assertFalse(api.is_old_order(
            {"created_at": "2027-01-03T00:00:00+05:00"}, "2027-01-03"))
        self.assertFalse(api.is_old_order(
            {"created_at": "2026-12-01"}, None))
        self.assertFalse(api.is_old_order({}, "2027-01-03"))

    def test_setting_wins_over_clearance(self):
        frappe = fake_frappe()
        api = load_orders(frappe)
        self.assertEqual(api.cutover_date(settings("2027-01-03")),
                         "2027-01-03")
        frappe.get_list.assert_not_called()

    def test_clearance_cutover_used_when_setting_empty(self):
        frappe = fake_frappe()
        frappe.get_meta.return_value.has_field.return_value = True
        frappe.get_list.return_value = [NS(cutover_date="2027-01-03")]
        api = load_orders(frappe)
        self.assertEqual(api.cutover_date(settings()), "2027-01-03")

    def test_no_cutover_anywhere(self):
        frappe = fake_frappe()
        frappe.get_meta.return_value.has_field.return_value = True
        frappe.get_list.return_value = []
        api = load_orders(frappe)
        self.assertIsNone(api.cutover_date(settings()))

    def test_garbage_cutover_never_marks(self):
        api = load_orders(fake_frappe())
        self.assertFalse(api.is_old_order(
            {"created_at": "2026-11-01"}, "<MagicMock>"))
        frappe = fake_frappe()
        frappe.get_meta.return_value.has_field.return_value = True
        frappe.get_list.return_value = []
        api = load_orders(frappe)
        self.assertIsNone(api.cutover_date(settings("<MagicMock>")))

    def test_public_marks_old(self):
        api = load_orders(fake_frappe())
        order = dict(id="1", name="#1001", created_at="2026-11-01",
                     financial_status="pending",
                     fulfillment_status="unfulfilled", buyer="B",
                     phone="", city="", items_count=1,
                     shipping=0, total=999, currency="PKR")
        public = api._public(order, {}, "2027-01-03")
        self.assertTrue(public["old"])
        self.assertEqual(public["cutover_date"], "2027-01-03")


class ImportGuardTest(unittest.TestCase):
    def _api(self, created_at):
        frappe = fake_frappe()
        frappe.get_single.return_value = settings("2027-01-03")
        frappe.db.get_value.return_value = None
        order = dict(id="1", name="#1001", created_at=created_at)
        api = load_orders(frappe, fetch_order=lambda *a: order)
        return api

    def test_old_order_rejected_without_confirm(self):
        api = self._api("2026-11-01T10:00:00+05:00")
        with self.assertRaises(ValueError) as caught:
            api.import_shopify_orders(["1"])
        self.assertIn("before the cutover date", str(caught.exception))
        self.assertIn("#1001", str(caught.exception))

    def test_old_order_passes_guard_with_confirm(self):
        api = self._api("2026-11-01T10:00:00+05:00")
        # Guard passes; failure later (order doc build) proves it got past.
        with patch.object(api, "_order_doc",
                          side_effect=ValueError("later stage")):
            with self.assertRaises(ValueError) as caught:
                api.import_shopify_orders(["1"], confirm_old=1)
        self.assertEqual(str(caught.exception), "later stage")

    def test_new_order_needs_no_confirm(self):
        api = self._api("2027-01-10T10:00:00+05:00")
        with patch.object(api, "_order_doc",
                          side_effect=ValueError("later stage")):
            with self.assertRaises(ValueError) as caught:
                api.import_shopify_orders(["1"])
        self.assertEqual(str(caught.exception), "later stage")


if __name__ == "__main__":
    unittest.main()
