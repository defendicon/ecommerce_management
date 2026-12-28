from unittest import TestCase
from decimal import Decimal
from types import SimpleNamespace as Row
from ecommerce_management.bulk import parse_slips, tax, statement_issue, invoice_summary


class Bulk(TestCase):
    def setUp(self):
        self.row = dict(date="01 March 2026", cod=500, fee=20, status="Delivered")

    def test_manual(self):
        slips = parse_slips("INV1\t00001\t20.50\nINV2 00002 0", "2026-03-01")
        self.assertEqual(len(slips), 2)
        self.assertEqual(slips[0]["tracking"], "00001")

    def test_excel(self):
        slips = parse_slips("INV1 X00001", None, {"X00001": self.row})
        self.assertEqual(slips[0]["fee"], "20")
        self.assertEqual(slips[0]["booking_date"], "2026-03-01")
        with self.assertRaises(ValueError):
            parse_slips("INV1 00001", None, {"X00001": self.row})

    def test_duplicates(self):
        for text in ["A 12345 1\nA 22222 1", "A 12345 1\nB 12345 2", "A 12345 -1"]:
            with self.assertRaises(ValueError):
                parse_slips(text, "2026-03-01")

    def test_delivery(self):
        ship = Row(booking_date="2026-03-01", cod=500, fee=20, historical_review=None,
                   return_received=0, sync_error=0, status="")
        self.assertFalse(statement_issue(ship, self.row))
        for field, value in [("fee", 21), ("cod", 499), ("status", "Delivered"),
                             ("return_received", 1), ("historical_review", "Old")]:
            self.assertTrue(statement_issue(Row(**(vars(ship) | {field:value})), self.row))
        self.assertTrue(statement_issue(ship, dict(self.row, status="Return Submitted")))

    def test_candidates(self):
        sale = dict(name="A", custom_cn_number="00001", grand_total=500, posting_date="2026-03-01")
        rows = {"X00001":self.row}
        self.assertIn("Verify short CN", invoice_summary([sale], rows)["X00001"])
        self.assertFalse(invoice_summary([sale, dict(sale, name="B")], rows))

    def test_rate(self):
        self.assertEqual(tax(1200.25, 2), Decimal("24.01"))
        with self.assertRaises(ValueError):
            tax(500, 101)


class Actions(TestCase):
    def setUp(self):
        import json
        import sys
        from datetime import date
        from unittest.mock import MagicMock, patch
        from importlib.util import module_from_spec, spec_from_file_location
        from pathlib import Path
        db = self.db = MagicMock()
        db.whitelist.side_effect = lambda **kw: lambda fn: fn
        db.throw.side_effect = ValueError
        db.parse_json.side_effect = json.loads
        db.db.exists.side_effect = lambda dt, *args: dt == "EC Courier"
        utils = Row(getdate=date.fromisoformat, nowdate=lambda: "2026-03-01")
        sale = self.sale = Row(name="A", custom_ec_cn=None, outstanding_amount=500,
            rounded_total=0, grand_total=500, posting_date=date(2026,3,1), get=lambda k:None,
            check_permission=MagicMock())
        booking = Row(_invoice=MagicMock(return_value=sale), book=MagicMock(return_value="00001"))
        spec = spec_from_file_location("ecommerce_management.bulk_test",
            Path(__file__).parents[1] / "ecommerce_management/bulk_actions.py")
        self.api = module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe":db, "frappe.utils":utils, "ecommerce_management.booking":booking}):
            spec.loader.exec_module(self.api)
        self.args = dict(text="A 00001 20", booking_date="2026-03-01", courier="TCS", terms="Credit")

    def test_confirm(self):
        import json
        rows = self.api.slips(**self.args)
        self.api.book.assert_not_called()
        self.assertEqual(self.api.slips(**self.args,confirmed=json.dumps(rows)), ["00001"])

    def test_stale_or_partial(self):
        import json
        rows = self.api.slips(**self.args)
        self.sale.outstanding_amount = 100
        with self.assertRaises(ValueError):
            self.api.slips(**self.args,confirmed=json.dumps(rows))
        self.sale.grand_total = 100
        with self.assertRaises(ValueError):
            self.api.slips(**self.args,confirmed=json.dumps(rows))
        self.api.book.assert_not_called()
