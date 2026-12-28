from unittest import TestCase
from decimal import Decimal
from types import SimpleNamespace as Row
from ecommerce_management.archive import plan, recheck
from ecommerce_management.legacy import compare
from ecommerce_management.matching import match


class ArchiveTest(TestCase):
    def setUp(self):
        self.sales = [dict(name="INV", custom_cn_number="01234", posting_date="2026-11-20", grand_total=120)]
        self.rows = {"A-01234": dict(date="20 November 2026", cod=Decimal(120), fee=Decimal(20), status="Delivered")}
        self.matches = compare(self.sales, self.rows)
        self.choice = dict(invoice="INV", cn="A-01234", date="2026-11-20", cod="120", fee="20")

    def test_exact(self):
        row = plan(self.matches, self.rows, [self.choice])[0]
        self.assertEqual(row["terms"], "Historical")
        self.assertEqual(row["fee"], 20)

    def test_stale_or_duplicate(self):
        for batch in ([], [self.choice]*2, [dict(self.choice, fee="0")], [dict(self.choice, cn="XX")]):
            with self.assertRaises(ValueError):
                plan(self.matches, self.rows, batch)

    def test_exception(self):
        for change in (dict(issue="Duplicate"), dict(open_balance=True)):
            with self.assertRaises(ValueError):
                plan([dict(self.matches[0], **change)], self.rows, [self.choice])

    def test_locked_sale(self):
        sale = Row(outstanding_amount=0, docstatus=1, is_return=0, currency="PKR", company="Co",
                   customer="Shop", name="INV", as_dict=lambda: self.sales[0])
        cfg = Row(company="Co",customer="Shop")
        row = plan(self.matches, self.rows, [self.choice])[0]
        recheck(sale,cfg,row,self.rows)
        sale.outstanding_amount = 1
        with self.assertRaises(ValueError):
            recheck(sale,cfg,row,self.rows)

    def test_block_in_preview(self):
        result = match(["CN"], {"CN":Row(invoice="INV", historical_review="R")}, {},set(),None)
        self.assertEqual(result[0]["issue"], "Archived delivery")
