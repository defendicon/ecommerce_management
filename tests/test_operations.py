from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import MagicMock, patch
import importlib.util
from pathlib import Path
import sys

from ecommerce_management.operations import delivery_allowed, phone_variants, validate_batch


class Operations(TestCase):
    def test_phone(self):
        variants = phone_variants("+92 300 1234567")
        for number in ("03001234567", "0300-1234567", "+923001234567", "923001234567"):
            self.assertIn(number, variants)

    def test_no_suffix_search(self):
        for bad in ("", "%", "1234567", "03001234567%", 1234):
            with self.assertRaises(ValueError):
                phone_variants(bad)

    def test_batch_validation(self):
        validate_batch(["AB123"], "Reference")
        for names, ref in [([], "a"), (["AB123","ab123"], "x"), (["ab123"], " "),
                           ([str(x+10000) for x in range(51)], "x")]:
            with self.assertRaises(ValueError):
                validate_batch(names, ref)

    def setUp(self):
        self.ship = Row(name="AB123", invoice="INV", status="In Transit", return_received=0,
                        sync_error=0, check_permission=MagicMock(), db_set=MagicMock(), add_comment=MagicMock())
        self.sale = Row(name="INV", custom_ec_cn="AB123", docstatus=1, is_return=0,
                        customer="Shop", company="Co", check_permission=MagicMock())
        self.cfg = Row(company="Co", customer="Shop")

    def test_invalid_states(self):
        self.assertTrue(delivery_allowed(self.ship, self.sale, self.cfg))
        for status in ("Return Submitted", "MOVED to ORIGIN BRANCH", "Cancelled", "Delivered"):
            self.ship.status = status
            self.assertFalse(delivery_allowed(self.ship, self.sale, self.cfg))
        self.ship.status = None
        self.sale.customer = "Other"
        self.assertFalse(delivery_allowed(self.ship, self.sale, self.cfg))

    def test_batch_atomic_validation(self):
        db = MagicMock()
        db.whitelist.side_effect = lambda **kw: lambda fn: fn
        db.get_single.return_value = self.cfg
        db.throw.side_effect = ValueError
        other = Row(**{**vars(self.ship), "name":"CD456","return_received":1})
        db.get_doc.side_effect = [self.ship, self.sale, other, self.sale]
        spec = importlib.util.spec_from_file_location("ecommerce_management.test_api",
                Path(__file__).parents[1] / "ecommerce_management/api.py")
        api = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe":db, "ecommerce_management.sync":MagicMock()}):
            spec.loader.exec_module(api)
            with self.assertRaises(ValueError):
                api.verify_batch(["AB123","CD456"], "Reference")
            self.ship.db_set.assert_not_called()
            self.ship.add_comment.assert_not_called()
            db.get_doc.side_effect = [self.ship, self.sale]
            self.assertEqual(api.verify_batch(["AB123"], "Reference"), 1)
            self.ship.db_set.assert_called_once()
