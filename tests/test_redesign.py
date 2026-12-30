"""Redesign tests: Shopify import, dispatch, statement sync and payout.

Fake ERP and mocked HTTP only; no bench, store or courier is contacted.
All names, numbers and amounts below are synthetic.
"""
import importlib.util
import json
import sys
import unittest
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from ecommerce_management.shopify import (TokenCache, exchange_token, fetch_order,
                                        fetch_orders, normalize_order, store_host)

ROOT = Path(__file__).parents[1] / "ecommerce_management"


def load_module(name, filename, frappe, utils=None):
    spec = importlib.util.spec_from_file_location(f"ecommerce_management.{name}", ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    modules = {"frappe": frappe}
    if utils is not None:
        modules["frappe.utils"] = utils
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


def fake_frappe():
    db = MagicMock()
    db.whitelist.side_effect = lambda **kw: lambda fn: fn
    def throw(message):
        raise ValueError(message)
    db.throw.side_effect = throw
    db.parse_json.side_effect = json.loads
    return db


class FakeDoc:
    def __init__(self, name="DOC-1"):
        self.name = name
        self.items = []
        self.collections = []
        self.cuttings = []
        self.inserted = self.submitted = False
        self.docstatus = 0

    def update(self, values):
        self.__dict__.update(values)
        return self

    def append(self, field, row):
        getattr(self, field).append(NS(**row) if isinstance(row, dict) else row)

    def insert(self):
        self.inserted = True
        return self

    def submit(self):
        self.submitted = True
        self.docstatus = 1
        return self

    def get(self, key):
        return getattr(self, key, None)

    def set(self, key, value):
        setattr(self, key, value)


class Cfg:
    def __init__(self, **values):
        self.__dict__.update(values)

    def get(self, key):
        return getattr(self, key, None)

    def get_password(self, field, raise_exception=True):
        # Like Frappe: an unset Password field has no stored secret.
        if not getattr(self, field, None):
            if raise_exception:
                raise Exception(f"Password not found for EC Settings {field}")
            return None
        return "test-token" if field == "shopify_access_token" else None


RAW_ORDER = {
    "id": 111, "name": "#1001", "order_number": 1001,
    "created_at": "2026-12-28T10:00:00+05:00",
    "financial_status": "pending", "fulfillment_status": None,
    "currency": "PKR", "total_price": "1449.00", "phone": "03000000000",
    "customer": {"first_name": "Test", "last_name": "Buyer", "phone": "03000000000"},
    "shipping_address": {"name": "Test Buyer", "phone": "03000000000",
                         "address1": "1 Test Street", "city": "Lahore",
                         "province": "Punjab", "zip": "54000", "country": "Pakistan"},
    "line_items": [{"sku": "ITEM-1", "title": "Test Item", "variant_title": "Red",
                    "quantity": 1, "price": "1199.00", "discount_allocations": []}],
    "shipping_lines": [{"price": "250.00"}],
}


class ShopifyParsing(unittest.TestCase):
    def test_normalize(self):
        order = normalize_order(RAW_ORDER)
        self.assertEqual(order["id"], "111")
        self.assertEqual(order["buyer"], "Test Buyer")
        self.assertEqual(order["fulfillment_status"], "unfulfilled")
        self.assertEqual(order["shipping"], Decimal("250.00"))
        self.assertEqual(order["total"], Decimal("1449.00"))
        self.assertEqual(order["items"][0]["sku"], "ITEM-1")

    def test_store_host(self):
        self.assertEqual(store_host("https://example.myshopify.com/"), "example.myshopify.com")
        self.assertEqual(store_host("example.myshopify.com"), "example.myshopify.com")
        for bad in ("", "http://example.myshopify.com", "not a url"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store_host(bad)

    def _connection(self, status, payload):
        seen = {}

        class Response:
            pass

        response = Response()
        response.status = status
        response.read = lambda limit: json.dumps(payload).encode()

        class Connection:
            def __init__(self, host, timeout):
                seen["host"] = host

            def request(self, method, path, body=None, headers=None):
                seen.update(method=method, path=path, body=body, headers=headers)

            def getresponse(self):
                return response

            def close(self):
                seen["closed"] = True

        return Connection, seen

    def test_fetch_orders(self):
        connection, seen = self._connection(200, {"orders": [RAW_ORDER]})
        orders = fetch_orders("example.myshopify.com", "secret", "2025-01",
                              connection_factory=connection)
        self.assertEqual(len(orders), 1)
        self.assertIn("/admin/api/2025-01/orders.json?", seen["path"])
        self.assertIn("fulfillment_status=unfulfilled", seen["path"])
        self.assertEqual(seen["headers"]["X-Shopify-Access-Token"], "secret")
        self.assertTrue(seen["closed"])

    def test_fetch_order_and_errors(self):
        connection, _ = self._connection(200, {"order": RAW_ORDER})
        self.assertEqual(fetch_order("example.myshopify.com", "t", None, 111,
                                     connection_factory=connection)["name"], "#1001")
        connection, _ = self._connection(401, {})
        with self.assertRaises(ValueError):
            fetch_orders("example.myshopify.com", "bad", None, connection_factory=connection)
        with self.assertRaises(ValueError):
            fetch_orders("example.myshopify.com", "", None)

    def test_token_exchange_and_cache_refresh(self):
        calls = []

        def factory(host, timeout):
            calls.append(host)
            seen = self._connection(200, {"access_token": f"token-{len(calls)}",
                                          "expires_in": 86400})[0]
            return seen(host, timeout)

        token, expires_at = exchange_token("example.myshopify.com", "cid", "secret",
                                           now=1000, connection_factory=factory)
        self.assertEqual((token, expires_at), ("token-1", 1000 + 86400))
        cache = TokenCache()
        first = cache.get("example.myshopify.com", "cid", "secret",
                          now=2000, connection_factory=factory)
        again = cache.get("example.myshopify.com", "cid", "secret",
                          now=3000, connection_factory=factory)
        self.assertEqual(first, again)
        refreshed = cache.get("example.myshopify.com", "cid", "secret",
                              now=2000 + 86400, connection_factory=factory)
        self.assertNotEqual(refreshed, first)
        self.assertEqual(len(calls), 3)

    def test_static_token_fallback_and_missing_credentials(self):
        cache = TokenCache()
        self.assertEqual(cache.get("example.myshopify.com", static_token="shpat_legacy"),
                         "shpat_legacy")
        with self.assertRaises(ValueError):
            cache.get("example.myshopify.com")
        connection, _ = self._connection(401, {})
        with self.assertRaisesRegex(ValueError, "rejected the app credentials"):
            exchange_token("example.myshopify.com", "cid", "wrong",
                           connection_factory=connection)


class ShopifyImport(unittest.TestCase):
    def setUp(self):
        self.db = fake_frappe()
        utils = NS(nowdate=lambda: "2026-12-30",
                   add_days=lambda day, n: str(date.fromisoformat(day) + timedelta(days=n)))
        self.api = load_module("orders_test", "orders.py", self.db, utils)
        self.cfg = Cfg(company="Co", customer="Shop", shopify_store_url="example.myshopify.com",
                       shopify_api_version="2025-01", shipping_item="SHIP",
                       shopify_access_token="********",  # masked, as Frappe returns it
                       fallback_item=None, dispatch_warehouse="Main")
        self.db.get_single.return_value = self.cfg
        self.db.db.exists.side_effect = lambda dt, name: name == "ITEM-1"
        self.db.db.get_value.return_value = None
        self.doc = FakeDoc("SO-1")
        self.db.new_doc.return_value = self.doc
        self.api.fetch_order = lambda *a, **kw: normalize_order(RAW_ORDER)
        self.api.fetch_orders = lambda *a, **kw: [normalize_order(RAW_ORDER)]

    def test_import_creates_submitted_sales_order(self):
        created = self.api.import_shopify_orders(["111"])
        self.assertEqual(created[0]["sales_order"], "SO-1")
        self.assertTrue(self.doc.inserted and self.doc.submitted)
        self.assertEqual(self.doc.customer, "Shop")
        self.assertEqual(self.doc.custom_ec_shopify_order_id, "111")
        self.assertEqual(self.doc.custom_ec_buyer, "Test Buyer")
        self.assertEqual([(row.item_code, row.qty, row.rate) for row in self.doc.items],
                         [("ITEM-1", 1, 1199.0), ("SHIP", 1, 250.0)])
        self.assertEqual(self.doc.items[0].warehouse, "Main")

    def test_duplicate_rejected(self):
        self.db.db.get_value.return_value = "SO-9"
        with self.assertRaisesRegex(ValueError, "already imported"):
            self.api.import_shopify_orders(["111"])
        self.assertFalse(self.doc.inserted)

    def test_unknown_sku_named_and_fallback(self):
        self.db.db.exists.side_effect = lambda dt, name: False
        with self.assertRaisesRegex(ValueError, "ITEM-1"):
            self.api.import_shopify_orders(["111"])
        self.cfg.fallback_item = "GENERIC"
        self.api.import_shopify_orders(["111"])
        self.assertEqual(self.doc.items[0].item_code, "GENERIC")

    def test_shipping_item_required(self):
        self.cfg.shipping_item = None
        with self.assertRaisesRegex(ValueError, "shipping item"):
            self.api.import_shopify_orders(["111"])

    def test_list_flags_imported(self):
        self.db.get_list.return_value = [NS(name="SO-1", custom_ec_shopify_order_id="111")]
        rows = self.api.list_shopify_orders()
        self.assertTrue(rows[0]["already_imported"])
        self.assertEqual(rows[0]["sales_order"], "SO-1")
        self.assertEqual(rows[0]["total"], "1449.00")


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.db = fake_frappe()
        utils = NS(getdate=date.fromisoformat, nowdate=lambda: "2026-12-30")
        self.api = load_module("dispatch_test", "dispatch.py", self.db, utils)
        self.cfg = Cfg(company="Co", customer="Shop", default_courier="PostEx",
                       invoice_on_dispatch=1, dispatch_warehouse=None)
        self.db.get_single.return_value = self.cfg
        self.order = NS(name="SO-1", company="Co", customer="Shop", docstatus=1,
                        currency="PKR", grand_total=1449,
                        custom_ec_buyer="Test Buyer", custom_ec_phone="03000000000",
                        custom_ec_address="1 Test Street",
                        custom_ec_shopify_order_id="111",
                        custom_ec_shopify_order_name="#1001", custom_ec_cn=None,
                        check_permission=MagicMock(), has_permission=lambda p: True,
                        db_set=MagicMock())
        self.order.get = lambda key: getattr(self.order, key, None)
        self.db.get_doc.return_value = self.order
        self.db.db.exists.return_value = True
        self.db.db.get_value.return_value = None
        self.note, self.invoice = FakeDoc("DN-1"), FakeDoc("INV-1")
        self.invoice.grand_total = 1449
        self.api._mappers = lambda: (lambda name: self.note, lambda name: self.invoice)
        self.booked = {}
        self.api.book = lambda **kw: self.booked.update(kw) or kw["tracking"]
        self.args = dict(sales_order="SO-1", courier="PostEx", tracking="08640-04-000000001",
                         booking_date="2026-12-30", fee="246.99", cod=1449)

    def test_dispatch_creates_note_invoice_shipment(self):
        result = self.api.dispatch(**self.args)
        self.assertEqual(result["delivery_note"], "DN-1")
        self.assertTrue(self.note.submitted and self.invoice.submitted)
        self.assertEqual(self.invoice.update_stock, 0)
        self.assertEqual(self.invoice.custom_ec_cn, "08640-04-000000001")
        self.assertEqual(self.invoice.custom_ec_order, "#1001")
        self.assertEqual(self.booked["sales_order"], "SO-1")
        self.assertEqual(self.booked["delivery_note"], "DN-1")
        self.assertEqual(self.booked["terms"], "Credit")
        self.order.db_set.assert_called_once_with("custom_ec_cn", "08640-04-000000001")

    def test_dispatch_draft_invoice_when_setting_off(self):
        self.cfg.invoice_on_dispatch = 0
        ship = FakeDoc("08640-04-000000001")
        self.db.new_doc.return_value = ship
        result = self.api.dispatch(**self.args)
        self.assertFalse(result["invoice_submitted"])
        self.assertTrue(self.invoice.inserted and not self.invoice.submitted)
        self.assertTrue(ship.inserted)
        self.assertEqual(ship.sales_order, "SO-1")
        self.assertEqual(ship.delivery_note, "DN-1")

    def test_duplicate_dispatch_rejected(self):
        self.db.db.get_value.return_value = "08640-04-000000001"
        with self.assertRaises(ValueError):
            self.api.dispatch(**self.args)
        self.assertFalse(self.note.inserted)

    def test_cod_must_match_order_total(self):
        with self.assertRaises(ValueError):
            self.api.dispatch(**(self.args | dict(cod=1000)))


def ship_row(**values):
    base = dict(status="", fee=200, cod=500, invoice="INV", return_received=0,
                historical_review=None, sync_error=0, terms="Credit")
    base.update(values)
    return NS(**base)


class StatementPlan(unittest.TestCase):
    def setUp(self):
        self.db = fake_frappe()
        utils = NS(getdate=date.fromisoformat, nowdate=lambda: "2026-12-30",
                   now_datetime=lambda: "2026-12-30 10:00:00")
        self.api = load_module("statement_test", "statement.py", self.db, utils)

    def row(self, status="Delivered", cod="500", fee="200"):
        return dict(status=status, cod=Decimal(cod), fee=Decimal(fee))

    def test_status_mapping(self):
        self.assertEqual(self.api.map_status(" MOVED to ORIGIN BRANCH "), "Moved to Origin Branch")
        self.assertEqual(self.api.map_status("UnDelivered"), "UnDelivered")
        self.assertEqual(self.api.map_status("Delivered"), "Delivered")

    def test_sync_updates_and_fee_correction(self):
        rows = {"A": self.row(fee="246.99"), "B": self.row("Return Submitted"),
                "C": self.row(), "D": self.row()}
        ships = {"A": ship_row(), "B": ship_row(status="In Transit"),
                 "C": ship_row(status="Delivered")}
        updates, exceptions = self.api.plan_status_sync(rows, ships, {"C"}, defaultdict(Decimal))
        self.assertEqual([(u["cn"], u["status"], u["fee"]) for u in updates],
                         [("A", "Delivered", "246.99"), ("B", "Return Submitted", None)])
        self.assertEqual([e["cn"] for e in exceptions], ["D"])

    def test_sync_never_overwrites_final_or_settled(self):
        rows = {"A": self.row("Return Submitted"), "B": self.row("UnDelivered"),
                "C": self.row(cod="999")}
        ships = {"A": ship_row(status="Delivered"), "B": ship_row(return_received=1),
                 "C": ship_row()}
        updates, exceptions = self.api.plan_status_sync(rows, ships, {"A"}, defaultdict(Decimal))
        self.assertEqual(updates, [])
        self.assertEqual(len(exceptions), 3)

    def test_fee_not_changed_after_cutting(self):
        rows = {"A": self.row(fee="300")}
        ships = {"A": ship_row(status="Delivered")}
        updates, exceptions = self.api.plan_status_sync(
            rows, ships, set(), defaultdict(Decimal, {"A": Decimal(100)}))
        self.assertEqual(updates, [])
        self.assertIn("fee not changed", exceptions[0]["issue"])

    def test_payout_plan(self):
        rows = {"A": self.row(), "B": self.row(), "C": self.row(cod="0"),
                "D": self.row("Return Submitted"), "E": self.row()}
        ships = {cn: ship_row(invoice="INV-" + cn, status="Delivered") for cn in "ABCE"}
        outstanding = {"INV-A": 500, "INV-B": 500, "INV-C": 0, "INV-E": 20}
        collections, exceptions = self.api.plan_payout(rows, ships, {"B"}, outstanding)
        self.assertEqual(collections, ["A"])
        self.assertEqual([e["cn"] for e in exceptions], ["B", "E"])


class PayoutVoucher(unittest.TestCase):
    """Synthetic voucher with the sample arithmetic: 17992 gross, 2% + 2%
    withholding, 3800 lump cutting, 13470 cash received."""

    def setUp(self):
        self.db = fake_frappe()
        utils = NS(getdate=lambda value: value)
        self.m = load_module("settlement_test", "settlement.py", self.db, utils)
        self.cfg = Cfg(enable_cod_posting=1, company="Co", customer="Shop",
                       receipt_account="Cash", income_wh_account="IT",
                       sales_wh_account="ST", booking_account="Fee",
                       rounding_account="Round", rounding_tolerance=5, cost_center="HQ")
        self.db.get_single.return_value = self.cfg
        self.db.db.get_value.side_effect = lambda dt, *a, **kw: "PKR" if dt == "Account" else None
        self.docs = {("EC Courier", "PostEx"): NS(receipt_account=None,
                                                  check_permission=MagicMock(),
                                                  get=lambda key: None),
                     ("Company", "Co"): NS(default_currency="PKR")}
        for name in ("Cash", "IT", "ST", "Fee", "Round"):
            self.docs["Account", name] = NS(
                name=name, disabled=0, is_group=0, account_currency="PKR", company="Co",
                account_type="Cash" if name == "Cash" else "Expense Account")
        cods = [2700, 1199, 1199, 1199, 1199, 1199, 1199, 1199, 3000, 2700, 1199]
        self.collections = []
        for index, cod in enumerate(cods, 1):
            cn = f"CN{index:02d}"
            self.collections.append(NS(shipment=cn))
            self._parcel(cn, cod=cod, fee=250, status="Delivered", booking_date=5)
        # Previous parcels whose charges the lump cutting pays for.
        self._parcel("OLD-RETURN", cod=2299, fee=2000, status="Return Submitted", booking_date=1)
        self._parcel("OLD-ZERO", cod=0, fee=1800, status="Delivered", booking_date=2)
        self._parcel("OLD-LATER", cod=1199, fee=500, status="Delivered", booking_date=3)
        self.db.get_doc.side_effect = lambda dt, name, **kw: self.docs[dt, name]
        self.db.get_list.return_value = [
            NS(name=cn, booking_date=day, historical_review=None)
            for cn, day in (("OLD-RETURN", 1), ("OLD-ZERO", 2), ("OLD-LATER", 3))]
        self.m.history = MagicMock(return_value=(set(), defaultdict(Decimal)))
        self.doc = NS(courier="PostEx", name="SET1", payment_id="V1", posting_date=10,
                      docstatus=1, collections=self.collections, cuttings=[],
                      voucher_cutting=3800, calculate_tax=1, income_rate=2, sales_rate=2,
                      income_wh=0, sales_wh=0, received=13470, db_set=MagicMock())
        self.doc.set = lambda key, value: setattr(self.doc, key, value)
        self.pe = self.db.new_doc.return_value
        self.pe.difference_amount = self.pe.unallocated_amount = 0
        self.pe.total_allocated_amount = 17992
        self.pe.received_amount = 13470

    def _parcel(self, cn, *, cod, fee, status, booking_date):
        self.docs["EC Shipment", cn] = NS(
            courier="PostEx", invoice=cn, cod=cod, fee=fee, terms="Credit",
            booking_date=booking_date, status=status, check_permission=MagicMock(),
            return_received=False, sync_error=False, historical_review=None)
        self.docs["Sales Invoice", cn] = NS(
            company="Co", customer="Shop", currency="PKR", is_return=False, docstatus=1,
            custom_ec_cn=cn, posting_date=1, name=cn, debit_to="Debtors",
            outstanding_amount=cod, check_permission=MagicMock())

    def test_voucher_arithmetic_and_fifo_allocation(self):
        self.m.post(self.doc)
        self.assertEqual(self.doc.gross, 17992)
        self.assertEqual((self.doc.income_wh, self.doc.sales_wh), (359.84, 359.84))
        self.assertEqual(self.doc.cutting, 3800)
        self.assertEqual(self.doc.expected, 13472.32)
        self.assertEqual(self.doc.difference, -2.32)
        self.assertEqual(self.doc.rounding, -2.32)
        self.assertEqual([(row.shipment, row.amount) for row in self.doc.cuttings],
                         [("OLD-RETURN", 2000.0), ("OLD-ZERO", 1800.0)])
        deductions = [call.args[1] for call in self.pe.append.call_args_list
                      if call.args[0] == "deductions"]
        self.assertEqual([row["amount"] for row in deductions],
                         [359.84, 359.84, 3800.0, 2.32])
        self.assertEqual(deductions[-1]["account"], "Round")
        self.pe.submit.assert_called_once()

    def test_rounding_above_tolerance_rejected(self):
        self.doc.received = 13400
        self.pe.received_amount = 13400
        with self.assertRaisesRegex(ValueError, "rounding tolerance"):
            self.m.post(self.doc)
        self.pe.submit.assert_not_called()

    def test_rounding_without_account_rejected(self):
        self.cfg.rounding_account = None
        with self.assertRaisesRegex(ValueError, "rounding account"):
            self.m.post(self.doc)

    def test_lump_exceeding_open_charges_rejected(self):
        self.doc.voucher_cutting = 9999
        with self.assertRaisesRegex(ValueError, "exceeds unpaid"):
            self.m.post(self.doc)

    def test_allocate_lump_partial_and_order(self):
        allocations = self.m.allocate_lump(250, [("B", "2026-01-02", Decimal(200)),
                                                 ("A", "2026-01-01", Decimal(200)),
                                                 ("C", "2026-01-03", Decimal(0))])
        self.assertEqual(allocations, {"A": Decimal(200), "B": Decimal(50)})
        with self.assertRaises(ValueError):
            self.m.allocate_lump(401, [("A", "2026-01-01", Decimal(400))])


if __name__ == "__main__":
    unittest.main()
