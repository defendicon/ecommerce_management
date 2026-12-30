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

from ecommerce_management.bundles import expand, validate_recipe
from ecommerce_management.shopify import (TokenCache, create_product, exchange_token,
                                        fetch_order, fetch_orders, fetch_products,
                                        normalize_order, normalize_product,
                                        suggested_sku, store_host, update_variant)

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
    "line_items": [{"sku": "ITEM-1", "variant_id": 555, "product_id": 444,
                    "title": "Test Item", "variant_title": "Red",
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
        self.assertEqual(order["items"][0]["variant_id"], "555")
        self.assertEqual(order["items"][0]["product_id"], "444")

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
        # Price rule: the Shopify online price lives on the order line
        # only; import never fetches or saves an Item (no standard_rate
        # is written to the item master).
        self.db.get_doc.assert_not_called()
        self.db.db.set_value.assert_not_called()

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

    def test_import_by_variant_link_when_sku_empty(self):
        # Old orders may carry an empty SKU from before product sync wrote
        # one back; the linked variant ID still identifies the Item.
        import copy
        raw = copy.deepcopy(RAW_ORDER)
        raw["line_items"][0]["sku"] = ""
        self.api.fetch_order = lambda *a, **kw: normalize_order(raw)
        self.db.db.exists.side_effect = lambda dt, name: False
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "ITEM-1" if dt == "Item" else None)
        self.api.import_shopify_orders(["111"])
        self.assertEqual(self.doc.items[0].item_code, "ITEM-1")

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



    def bundle_doc(self, **values):
        return NS(shopify_sku=values.get("shopify_sku", "COMBO"),
                  parent_item=values.get("parent_item"),
                  components=[NS(item="SCRUB", qty=1, is_gift=0),
                              NS(item="BLEACH", qty=1, is_gift=1),
                              NS(item="SACHET", qty=2, is_gift=1)])

    def test_import_expands_combo_gifts_at_zero(self):
        import copy
        raw = copy.deepcopy(RAW_ORDER)
        raw["line_items"][0].update(sku="COMBO", quantity=2, price="999.00",
                                    title="Combo Offer")
        raw["total_price"] = "2248.00"  # 2 x 999 + 250 shipping
        self.api.fetch_order = lambda *a, **kw: normalize_order(raw)
        # No ERP Item exists for the combo SKU: the recipe is keyed by the
        # Shopify SKU itself, so combo items never pile up in the Item list.
        self.db.db.exists.side_effect = lambda dt, name: False
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "COMBO" if dt == "EC Product Bundle"
            and filters.get("shopify_sku") == "COMBO" else None)
        self.db.get_doc.return_value = self.bundle_doc()
        self.api.import_shopify_orders(["111"])
        self.assertEqual([(r.item_code, r.qty, r.rate) for r in self.doc.items],
                         [("SCRUB", 2, 999.0), ("BLEACH", 2, 0.0),
                          ("SACHET", 4, 0.0), ("SHIP", 1, 250.0)])
        # COD total still equals the Shopify total.
        self.assertEqual(sum(r.qty * r.rate for r in self.doc.items), 2248.0)
        self.assertIn("Free gift with Combo Offer", self.doc.items[1].description)
        self.assertEqual(self.doc.items[1].delivery_date,
                         self.doc.items[0].delivery_date)
        self.assertEqual(self.doc.items[1].warehouse, "Main")

    def test_import_expands_bundle_by_variant_id_empty_sku(self):
        import copy
        raw = copy.deepcopy(RAW_ORDER)
        raw["line_items"][0].update(sku="", quantity=1, price="999.00",
                                    title="Combo Offer")
        raw["total_price"] = "1249.00"  # 999 + 250 shipping
        self.api.fetch_order = lambda *a, **kw: normalize_order(raw)
        self.db.db.exists.side_effect = lambda dt, name: False
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "COMBO" if dt == "EC Product Bundle"
            and filters.get("shopify_variant_id") == "555" else None)
        self.db.get_doc.return_value = self.bundle_doc()
        self.api.import_shopify_orders(["111"])
        self.assertEqual([(r.item_code, r.qty, r.rate) for r in self.doc.items],
                         [("SCRUB", 1, 999.0), ("BLEACH", 1, 0.0),
                          ("SACHET", 2, 0.0), ("SHIP", 1, 250.0)])

    def test_import_expands_legacy_parent_item_bundle(self):
        # Recipes created before SKU keying point at a combo Item; they
        # still expand after the line resolves to that item.
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "ITEM-1" if dt == "EC Product Bundle"
            and filters.get("parent_item") == "ITEM-1" else None)
        self.db.get_doc.return_value = self.bundle_doc(
            shopify_sku=None, parent_item="ITEM-1")
        self.api.import_shopify_orders(["111"])
        self.assertEqual([(r.item_code, r.rate) for r in self.doc.items],
                         [("SCRUB", 1199.0), ("BLEACH", 0.0),
                          ("SACHET", 0.0), ("SHIP", 250.0)])

    def test_disabled_bundle_ignored(self):
        # _bundle only returns enabled recipes; a disabled bundle means the
        # combo imports as a single line, exactly as before bundles existed.
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw: None)
        self.api.import_shopify_orders(["111"])
        self.assertEqual([(r.item_code, r.rate) for r in self.doc.items],
                         [("ITEM-1", 1199.0), ("SHIP", 250.0)])
        self.db.get_doc.assert_not_called()

class GiftBundles(unittest.TestCase):
    def recipe(self):
        return [NS(item="SCRUB", qty=1, is_gift=0),
                NS(item="BLEACH", qty=1, is_gift=1),
                NS(item="SACHET", qty=2, is_gift=1)]

    def test_validation_rules(self):
        validate_recipe("COMBO", self.recipe())
        with self.assertRaisesRegex(ValueError, "exactly one main"):
            validate_recipe("COMBO", [NS(item="A", qty=1, is_gift=1)])
        with self.assertRaisesRegex(ValueError, "exactly one main"):
            validate_recipe("COMBO", [NS(item="A", qty=1, is_gift=0),
                                      NS(item="B", qty=1, is_gift=0)])
        with self.assertRaisesRegex(ValueError, "combo SKU itself"):
            validate_recipe("COMBO", [NS(item="COMBO", qty=1, is_gift=0)])
        with self.assertRaisesRegex(ValueError, "Shopify combo SKU"):
            validate_recipe(None, self.recipe())
        with self.assertRaisesRegex(ValueError, "nested"):
            validate_recipe("COMBO", self.recipe(), nested_keys=["BLEACH"])
        with self.assertRaisesRegex(ValueError, "above zero"):
            validate_recipe("COMBO", [NS(item="A", qty=0, is_gift=0)])
        with self.assertRaisesRegex(ValueError, "twice"):
            validate_recipe("COMBO", [NS(item="A", qty=1, is_gift=0),
                                      NS(item="A", qty=1, is_gift=1)])

    def test_expand_main_full_price_gifts_zero(self):
        rows = expand("COMBO", self.recipe(), 2, Decimal("3998"))
        self.assertEqual(rows, [("SCRUB", Decimal(2), Decimal("3998"), False),
                                ("BLEACH", Decimal(2), Decimal(0), True),
                                ("SACHET", Decimal(4), Decimal(0), True)])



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


class CancellationCascade(unittest.TestCase):
    """Cancelling SO/DN/SI deletes the unsettled EC Shipment and frees CN."""

    def setUp(self):
        self.db = fake_frappe()
        utils = NS(getdate=date.fromisoformat, nowdate=lambda: "2026-12-30")
        self.api = load_module("dispatch_cancel_test", "dispatch.py", self.db, utils)
        self.ship = NS(name="08640-04-000000001", tracking="08640-04-000000001",
                       status="", return_received=0, historical_review=None,
                       booking_journal=None, sales_order="SO-1",
                       delivery_note="DN-1", invoice="INV-1",
                       check_permission=MagicMock())
        self.ship.get = lambda key: getattr(self.ship, key, None)
        self.shipments = [self.ship]
        self.settled_lines = set()
        self.cn = {("Sales Order", "SO-1"): self.ship.tracking,
                   ("Sales Invoice", "INV-1"): self.ship.tracking}
        self.cleared = []
        self.deleted = []

        def get_all(doctype, filters=None, fields=None, limit_page_length=None):
            field, value = next(iter(filters.items()))
            return [row for row in self.shipments
                    if getattr(row, field) == value]
        self.db.get_all.side_effect = get_all
        self.db.db.exists.side_effect = (
            lambda doctype, filters=None: doctype in ("Sales Order", "Sales Invoice")
            or (doctype, (filters or {}).get("shipment")) in self.settled_lines)
        self.db.db.get_value.side_effect = (
            lambda doctype, name, field: self.cn.get((doctype, name)))
        def set_value(doctype, name, values, update_modified=True):
            self.cleared.append((doctype, name, values))
            self.cn[(doctype, name)] = values.get("custom_ec_cn")
        self.db.db.set_value.side_effect = set_value
        def delete_doc(doctype, name, ignore_permissions=False):
            self.deleted.append((doctype, name, ignore_permissions))
            self.shipments = [r for r in self.shipments if r.name != name]
        self.db.delete_doc.side_effect = delete_doc

    def doc(self, doctype, name):
        doc = NS(doctype=doctype, name=name, custom_ec_cn=self.ship.tracking)
        doc.get = lambda key: getattr(doc, key, None)
        return doc

    def test_cancel_each_document_deletes_shipment_and_clears_cn(self):
        for doctype, name in (("Sales Invoice", "INV-1"),
                              ("Delivery Note", "DN-1"),
                              ("Sales Order", "SO-1")):
            self.setUp()
            doc = self.doc(doctype, name)
            self.api.cancel_linked_shipments(doc, "before_cancel")
            self.assertEqual(self.deleted,
                             [("EC Shipment", self.ship.name, True)])
            self.assertEqual(self.shipments, [])
            self.assertIsNone(self.cn[("Sales Order", "SO-1")])
            self.assertIsNone(self.cn[("Sales Invoice", "INV-1")])
            if doctype != "Delivery Note":
                self.assertIsNone(doc.custom_ec_cn)
            # Idempotent: on_cancel/on_trash after before_cancel is a no-op.
            self.api.cancel_linked_shipments(doc, "on_trash")
            self.assertEqual(len(self.deleted), 1)

    def test_final_status_blocks_with_clear_error(self):
        self.ship.status = "Delivered"
        with self.assertRaisesRegex(ValueError, "cannot be deleted.*final"):
            self.api.cancel_linked_shipments(self.doc("Sales Order", "SO-1"))
        self.assertEqual(self.deleted, [])
        self.assertEqual(self.shipments, [self.ship])

    def test_settlement_line_blocks_with_clear_error(self):
        self.settled_lines.add(("EC COD Line", self.ship.name))
        with self.assertRaisesRegex(ValueError, "EC Settlement"):
            self.api.cancel_linked_shipments(self.doc("Sales Invoice", "INV-1"))
        self.assertEqual(self.deleted, [])
        self.settled_lines = {("EC Cutting Line", self.ship.name)}
        with self.assertRaisesRegex(ValueError, "EC Settlement"):
            self.api.cancel_linked_shipments(self.doc("Delivery Note", "DN-1"))
        self.assertEqual(self.deleted, [])

    def test_booking_journal_and_return_block(self):
        self.ship.booking_journal = "JV-1"
        with self.assertRaisesRegex(ValueError, "Journal Entry"):
            self.api.assert_shipment_deletable(self.ship)
        self.ship.booking_journal = None
        self.ship.return_received = 1
        with self.assertRaisesRegex(ValueError, "return has already"):
            self.api.assert_shipment_deletable(self.ship)

    def test_manual_cancel_shipment_permission_and_safety(self):
        self.db.get_doc.return_value = self.ship
        result = self.api.cancel_shipment(self.ship.name)
        self.ship.check_permission.assert_called_once_with("delete")
        self.assertEqual(result["deleted"], self.ship.name)
        self.assertEqual(result["sales_order"], "SO-1")
        # Without delete permission the endpoint stops before deleting.
        self.setUp()
        self.db.get_doc.return_value = self.ship
        self.ship.check_permission.side_effect = PermissionError("no delete")
        with self.assertRaises(PermissionError):
            self.api.cancel_shipment(self.ship.name)
        self.assertEqual(self.deleted, [])
        # Settled shipment: manual delete is refused too.
        self.setUp()
        self.db.get_doc.return_value = self.ship
        self.settled_lines.add(("EC COD Line", self.ship.name))
        with self.assertRaisesRegex(ValueError, "EC Settlement"):
            self.api.cancel_shipment(self.ship.name)
        self.assertEqual(self.deleted, [])

    def test_redispatch_allowed_after_cancellation(self):
        # After the cascade the duplicate guards see no shipment and no CN,
        # so dispatching the same order again is not rejected as duplicate.
        self.api.cancel_linked_shipments(self.doc("Sales Order", "SO-1"))
        self.assertEqual(self.shipments, [])
        self.assertIsNone(self.cn[("Sales Order", "SO-1")])
        self.assertEqual(self.db.get_all(
            "EC Shipment", filters={"sales_order": "SO-1"}), [])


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

    def _payout_draft(self, courier):
        rows = {"A": self.row()}
        self.api._statement = lambda review, name: rows
        self.api._shipments = lambda statement: {"A": ship_row(status="Delivered")}
        self.api.history = lambda names, current: (set(), defaultdict(Decimal))
        self.api._apply = lambda updates: None
        self.db.get_list.return_value = [NS(name="INV", outstanding_amount=500)]
        self.db.get_doc.return_value = courier
        doc = FakeDoc("SET-DRAFT")
        doc.gross, doc.income_wh, doc.sales_wh, doc.expected = 500, 0, 0, 500
        self.db.new_doc.return_value = doc
        result = self.api.create_payout_draft("REV-1")
        self.assertEqual(result["collections"], 1)
        return doc

    def test_payout_draft_uses_courier_rates_exactly(self):
        # Each courier sets its own percentages: custom rates, a
        # legitimate 0% + 0%, and calculate_tax off must all survive
        # instead of being replaced by PostEx's 2% + 2%.
        for calculate_tax, income, sales in ((1, 1.5, 0.5), (1, 0, 0), (0, 3, 4)):
            doc = self._payout_draft(NS(calculate_tax=calculate_tax,
                                        income_rate=income, sales_rate=sales))
            self.assertEqual((doc.calculate_tax, doc.income_rate, doc.sales_rate),
                             (calculate_tax, income, sales))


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

    def test_custom_courier_rates_calculate(self):
        # Percentages differ per courier and may be overridden on the
        # settlement: 1.5% + 0.5% of 17,992, not the PostEx 2% + 2%.
        self.doc.docstatus = 0
        self.doc.income_rate, self.doc.sales_rate = 1.5, 0.5
        self.m.calculate(self.doc)
        self.assertEqual((self.doc.income_wh, self.doc.sales_wh), (269.88, 89.96))

    def test_calculate_tax_off_keeps_manual_withholding(self):
        self.doc.docstatus = 0
        self.doc.calculate_tax = 0
        self.doc.income_wh, self.doc.sales_wh = 100, 50
        self.m.calculate(self.doc)
        self.assertEqual((self.doc.income_wh, self.doc.sales_wh), (100, 50))

    def test_invalid_rates_rejected(self):
        for field, value in (("income_rate", 101), ("income_rate", -1),
                             ("sales_rate", 100.01), ("sales_rate", -0.5)):
            setattr(self.doc, field, value)
            with self.assertRaisesRegex(ValueError, "between 0 and 100"):
                self.m.calculate(self.doc)
            setattr(self.doc, field, 2)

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


RAW_PRODUCT = {
    "id": 444, "title": "Glow Combo", "status": "active",
    "variants": [
        {"id": 555, "title": "Red", "sku": "ITEM-1", "price": "1199.00",
         "inventory_quantity": 7, "barcode": "123"},
        {"id": 556, "title": "Blue", "sku": "", "price": "1299.00",
         "inventory_quantity": None, "barcode": None},
    ],
}


def product_row(**values):
    base = dict(name="ITEM-1", item_name="Glow Combo (Red)", standard_rate=1199,
                is_stock_item=1, disabled=0,
                custom_ec_shopify_product_id=None, custom_ec_shopify_variant_id=None)
    base.update(values)
    return NS(**base)


class ProductParsing(unittest.TestCase):
    def _connection(self, pages):
        seen = []

        class Connection:
            def __init__(self, host, timeout):
                pass

            def request(self, method, path, body=None, headers=None):
                seen.append(dict(method=method, path=path, body=body, headers=headers))
                self.page = pages[len(seen) - 1]

            def getresponse(self):
                status, payload, link = self.page
                response = NS(status=status)
                response.read = lambda limit: json.dumps(payload).encode()
                response.getheader = lambda name: link if name == "Link" else None
                return response

            def close(self):
                pass

        return Connection, seen

    def test_normalize_and_suggested_sku(self):
        product = normalize_product(RAW_PRODUCT)
        self.assertEqual(product["variants"][0]["sku"], "ITEM-1")
        self.assertEqual(product["variants"][0]["price"], Decimal("1199.00"))
        self.assertIsNone(product["variants"][1]["inventory_quantity"])
        self.assertEqual(suggested_sku("Glow & Radiance Facial Combo!", "Buy 2 Get 1"),
                         "GLOW-RADIANCE-FACIAL-COMBO-BUY-2-GET-1")
        self.assertEqual(suggested_sku("Soap", "Default Title"), "SOAP")
        self.assertEqual(suggested_sku("Soap", "", taken={"SOAP", "soap-2"}), "SOAP-3")
        self.assertEqual(suggested_sku("", ""), "ITEM")

    def test_fetch_products_pagination_and_cap(self):
        link = '<https://example.myshopify.com/admin/api/2025-01/products.json' \
               '?limit=250&page_info=CURSOR2>; rel="next"'
        second = dict(RAW_PRODUCT, id=445, title="Second",
                      variants=[dict(RAW_PRODUCT["variants"][0], id=557, sku="ITEM-2")])
        connection, seen = self._connection(
            [(200, {"products": [RAW_PRODUCT]}, link),
             (200, {"products": [second]}, None)])
        products = fetch_products("example.myshopify.com", "secret", "2025-01",
                                  connection_factory=connection)
        self.assertEqual([row["id"] for row in products], ["444", "445"])
        self.assertIn("limit=250", seen[0]["path"])
        self.assertIn("page_info=CURSOR2", seen[1]["path"])
        connection, seen = self._connection([(200, {"products": [RAW_PRODUCT]}, link)])
        capped = fetch_products("example.myshopify.com", "secret", None,
                                max_products=1, connection_factory=connection)
        self.assertEqual(len(capped), 1)
        self.assertEqual(len(seen), 1)

    def test_write_calls(self):
        connection, seen = self._connection(
            [(200, {"variant": {"id": 556, "sku": "GLOW-BLUE"}}, None)])
        update_variant("example.myshopify.com", "secret", None, 556,
                       sku="GLOW-BLUE", connection_factory=connection)
        self.assertEqual(seen[0]["method"], "PUT")
        self.assertIn("/variants/556.json", seen[0]["path"])
        self.assertEqual(json.loads(seen[0]["body"])["variant"]["sku"], "GLOW-BLUE")
        connection, seen = self._connection([(201, {"product": RAW_PRODUCT}, None)])
        created = create_product("example.myshopify.com", "secret", None,
                                 title="Glow Combo", sku="ITEM-1", price=1199,
                                 connection_factory=connection)
        self.assertEqual(created["id"], "444")
        body = json.loads(seen[0]["body"])["product"]
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["variants"][0]["sku"], "ITEM-1")
        connection, _ = self._connection(
            [(403, {"errors": "requires write_products scope"}, None)])
        with self.assertRaisesRegex(ValueError, "write_products"):
            update_variant("example.myshopify.com", "secret", None, 556,
                           sku="X-1", connection_factory=connection)


class ProductSyncApi(unittest.TestCase):
    def setUp(self):
        self.db = fake_frappe()
        utils = NS(nowdate=lambda: "2026-12-30",
                   add_days=lambda day, n: str(date.fromisoformat(day) + timedelta(days=n)))
        # products.py imports helpers from orders.py; load that first.
        orders = load_module("orders", "orders.py", self.db, utils)
        sys.modules["ecommerce_management.orders"] = orders
        self.api = load_module("products_test", "products.py", self.db, utils)
        self.cfg = Cfg(company="Co", customer="Shop",
                       shopify_store_url="example.myshopify.com",
                       shopify_api_version="2025-01", shipping_item="SHIP",
                       fallback_item=None, default_item_group="Products",
                       shopify_access_token="********")
        self.db.get_single.return_value = self.cfg
        self.products = [normalize_product(RAW_PRODUCT)]
        self.api.fetch_products = lambda *a, **kw: self.products
        self.items = [product_row()]
        self.db.get_list.side_effect = (
            lambda doctype, **kw: self.items if doctype == "Item" else [])
        self.db.db.exists.side_effect = lambda dt, name: name in ("ITEM-1", "Products")
        self.db.db.get_value.return_value = None
        self.created = []
        self.db.new_doc.side_effect = lambda doctype: self.created.append(FakeDoc()) or self.created[-1]
        self.written = []
        self.api.update_variant = lambda *a, **kw: self.written.append((a, kw)) or {}

    def test_classify_statuses_and_diff(self):
        rows, mapped = self.api.classify(self.products, self.items)
        self.assertEqual([row["status"] for row in rows], ["mapped", "empty_sku"])
        self.assertEqual(rows[0]["diff"], [])
        self.assertEqual(rows[1]["suggested_sku"], "GLOW-COMBO-BLUE")
        self.assertEqual(mapped, {"ITEM-1"})
        changed = [product_row(item_name="Old Name", standard_rate=999)]
        rows, _ = self.api.classify(self.products, changed)
        # Name diff only: online vs retail price difference is expected
        # and must not be flagged or synced.
        self.assertEqual(rows[0]["diff"], ["name"])
        self.assertNotIn("item_price", rows[0])
        duplicate = [normalize_product(dict(
            RAW_PRODUCT, variants=[dict(RAW_PRODUCT["variants"][0]),
                                   dict(RAW_PRODUCT["variants"][0], id=558)]))]
        rows, _ = self.api.classify(duplicate, [])
        self.assertEqual([row["status"] for row in rows],
                         ["duplicate_sku", "duplicate_sku"])
        missing = [normalize_product(dict(
            RAW_PRODUCT, variants=[dict(RAW_PRODUCT["variants"][0], sku="NEW-1")]))]
        rows, _ = self.api.classify(missing, [])
        self.assertEqual(rows[0]["status"], "missing_in_erp")

    def bundle_row(self, **values):
        base = dict(name="COMBO-1", shopify_sku="COMBO-1",
                    shopify_variant_id=None, parent_item=None,
                    components=[NS(item="SCRUB", qty=1, is_gift=0),
                                NS(item="BLEACH", qty=1, is_gift=1)])
        base.update(values)
        return NS(**base)

    def test_classify_bundle_mapped_without_combo_item(self):
        products = [normalize_product(dict(RAW_PRODUCT, variants=[
            dict(RAW_PRODUCT["variants"][0], sku="COMBO-1"),
            dict(RAW_PRODUCT["variants"][1], sku="")]))]
        rows, mapped = self.api.classify(
            products, [], [self.bundle_row(),
                           self.bundle_row(name="COMBO-2", shopify_sku=None,
                                           shopify_variant_id="556")])
        self.assertEqual([row["status"] for row in rows],
                         ["bundle_mapped", "bundle_mapped"])
        self.assertIn("SCRUB x1 + BLEACH x1 (gift)", rows[0]["bundle_summary"])
        self.assertIn("no combo item needed", rows[0]["note"])
        self.assertEqual(rows[0]["item_code"], "")
        self.assertEqual(mapped, set())
        # Empty-SKU bundle row still gets an editable suggested SKU so it
        # can be written back to Shopify and onto the recipe.
        self.assertTrue(rows[1]["suggested_sku"])

    def test_create_refuses_bundle_mapped_combo(self):
        self.products = [normalize_product(dict(RAW_PRODUCT, variants=[
            dict(RAW_PRODUCT["variants"][0], sku="COMBO-1")]))]
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "COMBO-1" if dt == "EC Product Bundle" else None)
        results = self.api.create_items_from_shopify([{"variant_id": "555"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("no ERP combo Item is created", results[0]["error"])
        self.assertEqual(self.created, [])

    def test_create_empty_sku_bundle_writes_sku_back_only(self):
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "COMBO-2" if dt == "EC Product Bundle"
            and filters.get("shopify_variant_id") == "556" else None)
        results = self.api.create_items_from_shopify(
            [{"variant_id": "556", "sku": "COMBO-2"}])
        self.assertEqual(results[0]["status"], "bundle_sku_written")
        self.assertEqual(self.created, [])  # still no combo Item
        self.assertEqual(self.written[0][1]["sku"], "COMBO-2")
        self.db.db.set_value.assert_called_once_with(
            "EC Product Bundle", "COMBO-2", "shopify_sku", "COMBO-2")

    def test_list_includes_erp_only(self):
        self.items.append(product_row(name="ERP-ONLY", item_name="Only Here"))
        result = self.api.list_product_sync()
        self.assertEqual(result["total_rows"], 2)
        self.assertEqual([row["item_code"] for row in result["erp_only"]], ["ERP-ONLY"])
        # Picker for manual linking lists every active stock item,
        # including mapped ones, code + name only.
        self.assertEqual([row["item_code"] for row in result["erp_items"]],
                         ["ITEM-1", "ERP-ONLY"])
        self.assertEqual(result["total_erp_items"], 2)
        self.assertFalse(result["erp_items_capped"])

    def test_search_erp_items(self):
        self.cfg.fallback_item = "FALLBACK"
        seen = {}
        found = [product_row(name="SHIP", item_name="Shipping"),
                 product_row(name="Apricot Scrub 300g Jar",
                             item_name="Apricot Scrub 300g Jar"),
                 product_row(name="BLEACH-1", item_name="Bleach Cream",
                             is_stock_item=0)]
        found += [product_row(name=f"ITEM-{i}", item_name=f"Item {i}")
                  for i in range(30)]

        def get_list(doctype, **kw):
            seen.update(doctype=doctype, **kw)
            return found[:kw["limit_page_length"]]
        self.db.get_list.side_effect = get_list
        results = self.api.search_erp_items("apricot")
        # Shipping/fallback excluded, non-stock included and flagged,
        # results capped at 20 even though more rows were fetched.
        codes = [row["item_code"] for row in results]
        self.assertNotIn("SHIP", codes)
        self.assertEqual(len(results), 20)
        self.assertEqual(results[0]["item_code"], "Apricot Scrub 300g Jar")
        self.assertEqual(results[1]["is_stock_item"], 0)
        # Active items only, matched by code OR name, newest first.
        self.assertEqual(seen["doctype"], "Item")
        self.assertEqual(seen["filters"], {"disabled": 0})
        self.assertEqual(seen["or_filters"],
                         {"name": ["like", "%apricot%"],
                          "item_name": ["like", "%apricot%"]})
        self.assertEqual(seen["order_by"], "modified desc")
        self.db.has_permission.assert_called_with(
            "Item", ptype="read", throw=True)

    def test_search_erp_items_empty_and_wildcards(self):
        seen = {}
        self.db.get_list.side_effect = (
            lambda doctype, **kw: seen.update(kw) or [])
        self.assertEqual(self.api.search_erp_items(""), [])
        self.assertIsNone(seen["or_filters"])  # empty: most recent items
        self.api.search_erp_items("50%_off\\")
        # LIKE wildcards in the typed text match literally.
        self.assertEqual(seen["or_filters"]["name"],
                         ["like", "%50\\%\\_off\\\\%"])
        # Permission is enforced before any search runs.
        self.db.has_permission.side_effect = ValueError("no permission")
        with self.assertRaisesRegex(ValueError, "no permission"):
            self.api.search_erp_items("scrub")

    def test_create_missing_and_empty_sku_writeback(self):
        self.products = [normalize_product(dict(RAW_PRODUCT, variants=[
            dict(RAW_PRODUCT["variants"][0], sku="NEW-1"),
            RAW_PRODUCT["variants"][1]]))]
        results = self.api.create_items_from_shopify([
            {"variant_id": "555"}, {"variant_id": "556", "sku": "GLOW-BLUE"}])
        self.assertEqual([row["status"] for row in results], ["created", "created"])
        self.assertEqual([doc.item_code for doc in self.created], ["NEW-1", "GLOW-BLUE"])
        self.assertEqual(self.created[1].item_name, "Glow Combo (Blue)")
        self.assertEqual(self.created[1].custom_ec_shopify_variant_id, "556")
        for doc in self.created:
            self.assertFalse(hasattr(doc, "standard_rate"),
                             "Shopify price must not be saved to the Item")
        self.assertEqual(self.written[0][1]["sku"], "GLOW-BLUE")
        # Existing item is linked, never overwritten or recreated.
        results = self.api.create_items_from_shopify([{"variant_id": "555", "sku": "OTHER-1"}])
        self.assertEqual(results[0]["status"], "error")  # SKU rename is rejected

    def test_create_writeback_failure_creates_nothing(self):
        def reject(*a, **kw):
            raise ValueError("Shopify rejected the request (HTTP 403).")
        self.api.update_variant = reject
        results = self.api.create_items_from_shopify(
            [{"variant_id": "556", "sku": "GLOW-BLUE"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("write_products", results[0]["error"])
        self.assertEqual(self.created, [])

    def test_create_missing_item_group(self):
        self.cfg.default_item_group = None
        self.db.db.exists.side_effect = lambda dt, name: False
        with self.assertRaisesRegex(ValueError, "Default Item Group"):
            self.api.create_items_from_shopify([{"variant_id": "556", "sku": "X-1"}])

    def _item_doc(self, **values):
        doc = FakeDoc(values.pop("name", "ITEM-1"))
        doc.update(dict(item_name="Glow Combo (Red)", standard_rate=1199,
                        custom_ec_shopify_product_id=None,
                        custom_ec_shopify_variant_id=None,
                        check_permission=MagicMock()))
        doc.update(values)
        doc.saved = False
        doc.save = lambda: setattr(doc, "saved", True)
        return doc

    def _linkable_doc(self, name="Apricot Scrub 300g Jar", **values):
        doc = self._item_doc(name=name, item_name=name, **values)
        doc.disabled = values.get("disabled", 0)
        self.db.get_doc.return_value = doc
        self.db.db.exists.side_effect = (
            lambda dt, item: item in (name, "ITEM-1", "Products"))
        return doc

    def test_classify_mapped_via_manual_link(self):
        items = [product_row(name="Apricot Scrub 300g Jar",
                             item_name="Apricot Scrub 300g Jar",
                             custom_ec_shopify_variant_id="556")]
        rows, mapped = self.api.classify(self.products, items)
        # Empty-SKU variant maps through the stored variant link, even
        # though the ERP code is descriptive and differs from any SKU.
        self.assertEqual(rows[1]["status"], "mapped")
        self.assertEqual(rows[1]["item_code"], "Apricot Scrub 300g Jar")
        self.assertIn("Linked to ERP Item", rows[1]["note"])
        self.assertEqual(mapped, {"Apricot Scrub 300g Jar"})

    def test_link_existing_item_creates_nothing(self):
        self._linkable_doc()
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "linked")
        self.assertEqual(self.created, [])  # nothing created
        self.assertEqual(self.written, [])  # SKU not written by default
        self.db.db.set_value.assert_called_once_with(
            "Item", "Apricot Scrub 300g Jar",
            {"custom_ec_shopify_product_id": "444",
             "custom_ec_shopify_variant_id": "556"})

    def test_link_idempotent_and_conflicts(self):
        doc = self._linkable_doc(custom_ec_shopify_variant_id="556")
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "Apricot Scrub 300g Jar" if dt == "Item" else None)
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "already_linked")
        # Another Item already owns this variant: never stolen silently.
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "OTHER-ITEM" if dt == "Item" else None)
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("already linked to Item OTHER-ITEM", results[0]["error"])
        # This Item is linked to a different variant.
        doc.custom_ec_shopify_variant_id = "999"
        self.db.db.get_value.side_effect = lambda *a, **kw: None
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("already linked to Shopify variant 999", results[0]["error"])

    def test_link_missing_or_disabled_item(self):
        self._linkable_doc()
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "NOPE-1"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("does not exist", results[0]["error"])
        self._linkable_doc(disabled=1)
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("disabled", results[0]["error"])
        self.db.db.set_value.assert_not_called()

    def test_link_sku_matches_other_item_rejected(self):
        # Variant 555 has SKU ITEM-1, which is another ERP Item's code;
        # linking it elsewhere would still import as ITEM-1 by SKU.
        self._linkable_doc()
        results = self.api.link_items_to_shopify(
            [{"variant_id": "555", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("another ERP Item", results[0]["error"])
        self.db.db.set_value.assert_not_called()

    def test_link_write_sku_success_and_invalid(self):
        self._linkable_doc()
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar",
              "sku": "APRICOT-01", "write_sku": True}])
        self.assertEqual(results[0]["status"], "linked_sku_written")
        self.assertTrue(results[0]["sku_written"])
        self.assertEqual(self.written[0][1]["sku"], "APRICOT-01")
        # Descriptive codes with spaces cannot be written as a SKU;
        # rejected before anything is saved.
        self.db.db.set_value.reset_mock()
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar",
              "sku": "Apricot Scrub", "write_sku": True}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("no spaces", results[0]["error"])
        self.assertIn("link without writing", results[0]["error"])
        self.db.db.set_value.assert_not_called()

    def test_link_sku_write_failure_keeps_link(self):
        self._linkable_doc()
        def reject(*a, **kw):
            raise ValueError("Shopify rejected the request (HTTP 403).")
        self.api.update_variant = reject
        results = self.api.link_items_to_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar",
              "sku": "APRICOT-01", "write_sku": True}])
        self.assertEqual(results[0]["status"], "linked_sku_write_failed")
        self.assertFalse(results[0]["sku_written"])
        self.assertIn("ERP link saved", results[0]["error"])
        # The ERP link was still saved, so import works by variant ID.
        self.db.db.set_value.assert_called_once()

    def test_unlink_clears_fields_only(self):
        self._linkable_doc(custom_ec_shopify_variant_id="556")
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "Apricot Scrub 300g Jar" if dt == "Item" else None)
        results = self.api.unlink_items_from_shopify(
            [{"variant_id": "556", "item_code": "Apricot Scrub 300g Jar"}])
        self.assertEqual(results[0]["status"], "unlinked")
        self.assertEqual(self.written, [])  # Shopify SKU untouched
        self.db.db.set_value.assert_called_once_with(
            "Item", "Apricot Scrub 300g Jar",
            {"custom_ec_shopify_product_id": None,
             "custom_ec_shopify_variant_id": None})
        # Mapped by SKU only: nothing to clear, clear explanation.
        self.db.db.get_value.side_effect = lambda *a, **kw: None
        results = self.api.unlink_items_from_shopify(
            [{"variant_id": "555", "item_code": "ITEM-1"}])
        self.assertEqual(results[0]["status"], "error")
        self.assertIn("maps by SKU", results[0]["error"])

    def test_push_create_update_and_adopt(self):
        doc = self._item_doc(name="NEW-9", item_name="New Thing", standard_rate=500)
        self.db.get_doc.return_value = doc
        self.products = []
        created_with = {}
        def fake_create(*a, **kw):
            created_with.update(kw)
            return normalize_product(RAW_PRODUCT)
        self.api.create_product = fake_create
        results = self.api.push_items_to_shopify(["NEW-9"])
        self.assertEqual(results[0]["status"], "created_draft")
        # Draft with 0.00: ERP retail price is never pushed online.
        self.assertEqual(created_with["price"], 0)
        self.assertEqual(doc.custom_ec_shopify_variant_id, "555")
        self.assertTrue(doc.saved)
        # Linked item updates variant and single-variant title.
        self.products = [normalize_product(dict(
            RAW_PRODUCT, variants=[RAW_PRODUCT["variants"][0]]))]
        doc.custom_ec_shopify_variant_id = "555"
        titles = []
        self.api.update_product = lambda *a, **kw: titles.append(kw["title"])
        results = self.api.push_items_to_shopify(["NEW-9"])
        self.assertEqual(results[0]["status"], "updated")
        self.assertEqual(titles, ["New Thing"])
        # Linked update sends SKU only; Shopify price is never overwritten.
        self.assertEqual(self.written[-1][1], {"sku": "NEW-9"})
        # Unlinked item whose SKU already exists in Shopify adopts it.
        doc2 = self._item_doc(name="ITEM-1")
        self.db.get_doc.return_value = doc2
        written_before = len(self.written)
        results = self.api.push_items_to_shopify(["ITEM-1"])
        self.assertEqual(results[0]["status"], "linked_existing")
        self.assertEqual(doc2.custom_ec_shopify_variant_id, "555")
        # Adopting an existing variant writes nothing to Shopify.
        self.assertEqual(len(self.written), written_before)

    def test_update_items_from_shopify(self):
        doc = self._item_doc(item_name="Old", standard_rate=1)
        self.db.get_doc.return_value = doc
        self.db.db.get_value.side_effect = (
            lambda dt, filters, field=None, **kw:
            "ITEM-1" if dt == "Item" else None)
        results = self.api.update_items_from_shopify(["555"])
        self.assertEqual(results[0]["status"], "updated")
        self.assertEqual(doc.item_name, "Glow Combo (Red)")
        # Name only: ERP retail price is never overwritten by Shopify.
        self.assertEqual(doc.standard_rate, 1)
        self.assertTrue(doc.saved)


if __name__ == "__main__":
    unittest.main()
