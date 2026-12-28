"""Exercise shipment booking with a fake ERP, no external effects."""
from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import MagicMock, patch


class Booking(TestCase):
    def setUp(self):
        db = self.db = MagicMock()
        db.whitelist.side_effect = lambda **kw: lambda fn: fn
        db.throw.side_effect = ValueError
        utils = Row(getdate=date.fromisoformat, nowdate=lambda: "2026-12-28")
        spec = spec_from_file_location("ecommerce_management.booking_test",
            Path(__file__).parents[1] / "ecommerce_management/booking.py")
        self.api = module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": db, "frappe.utils": utils}):
            spec.loader.exec_module(self.api)
        db.get_single.return_value = Row(customer="Shop", company="Co", default_courier="PostEx")
        self.sale = db.get_doc.return_value = Row(name="INV", customer="Shop", company="Co",
            is_return=0, currency="PKR", docstatus=1, custom_ec_cn=None, outstanding_amount=1234,
            check_permission=MagicMock(), save=MagicMock(), has_permission=lambda p: True)
        db.db.get_value.return_value = None
        db.new_doc.return_value.name = "000-01"
        self.args = dict(courier="PostEx", invoice="INV", tracking="000-01", booking_date="2026-12-28",
                         fee="240.99", cod="1234")

    def test_submit_then_book(self):
        self.assertEqual(self.api.book(**self.args), "000-01")
        self.db.get_doc.assert_called_once_with("Sales Invoice", "INV", for_update=True)
        self.sale.check_permission.assert_any_call("write")
        self.db.has_permission.assert_called_with("EC Shipment", ptype="create", throw=True)
        self.sale.save.assert_called_once()
        self.assertEqual(self.sale.custom_ec_fee, 240.99)
        self.assertEqual(self.sale.custom_ec_terms, "Credit")
        self.assertEqual(self.sale.custom_ec_cn, "000-01")
        self.db.new_doc.assert_called_once_with("EC Shipment")
        self.db.new_doc.return_value.insert.assert_called_once()
        self.db.db.commit.assert_not_called()

    def test_tcs(self):
        self.api.book(**(self.args | dict(courier="TCS")))
        self.assertEqual(self.db.new_doc.return_value.update.call_args.args[0]["courier"], "TCS")

    def test_disabled(self):
        self.db.db.exists.return_value = False
        with self.assertRaises(ValueError):
            self.api.book(**self.args)
        self.sale.save.assert_not_called()

    def test_reference_required(self):
        args = dict(self.args, terms="Already Accounted")
        with self.assertRaises(ValueError):
            self.api.book(**args)
        self.sale.save.assert_not_called()
        self.api.book(**args, booking_journal="JV1")
        self.assertEqual(self.db.new_doc.return_value.update.call_args.args[0]["booking_journal"], "JV1")

    def test_zero(self):
        self.api.book(**(self.args | dict(cod=0, fee=0, terms="Paid at booking")))
        self.assertEqual(self.sale.custom_ec_terms, "Paid at booking")

    def test_duplicate(self):
        for existing in (["already"], [None, "already"]):
            self.db.db.get_value.side_effect = existing
            with self.assertRaises(ValueError):
                self.api.book(**self.args)
        self.sale.save.assert_not_called()

    def test_bad_slip(self):
        for change in (dict(cod=500), dict(fee=-1), dict(fee="NaN"), dict(terms="other"),
                       dict(booking_date="2027-01-01"), dict(tracking="bad/01")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.api.book(**(self.args | change))
        self.sale.save.assert_not_called()

    def test_wrong_invoice(self):
        for field, bad in (("is_return",1), ("docstatus",0), ("docstatus",2), ("company","Other"),
                           ("customer","Other"), ("custom_ec_cn","12345")):
            with patch.object(self.sale,field,bad), self.assertRaises(ValueError):
                self.api.book(**self.args)
        self.sale.save.assert_not_called()

    def test_no_partial_commit(self):
        self.db.new_doc.return_value.insert.side_effect = RuntimeError("duplicate")
        with self.assertRaises(RuntimeError):
            self.api.book(**self.args)
        self.db.db.commit.assert_not_called()

    def test_status(self):
        ship = Row(cod=1234, status="Delivered", return_received=0, sync_error=0)
        for due, settled, expected in [(0, True,"Settled"),(0, False,"Invoice cleared"),
                (1234, False,"Awaiting COD"),(123,False,"Check balance"),(123,True,"Check settlement")]:
            self.assertEqual(self.api._payment(ship,due,settled),expected)
        ship.return_received = 1
        self.assertEqual(self.api._payment(ship,1234,False),"Return under review")

    def test_not_booked(self):
        self.assertEqual(self.api.overview("INV"), {"can_book":True, "default_courier":"PostEx"})
        self.sale.save.assert_not_called()

    def test_no_permission(self):
        self.db.has_permission.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            self.api.book(**self.args)
        self.sale.save.assert_not_called()
