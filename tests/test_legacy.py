import unittest
from datetime import date
from decimal import Decimal
from ecommerce_management.legacy import compare


class Legacy(unittest.TestCase):
    def setUp(self):
        self.sale = dict(name="S1", posting_date=date(2026,1,2), grand_total=125,
                         custom_cn_number="01234")
        self.row = dict(date="02 January 2026", cod=Decimal(125), status="Delivered")
        self.rows = {"A-01234":self.row}

    def test_unique(self):
        self.assertFalse(compare([self.sale], self.rows)[0]["issue"])

    def test_duplicate_blocks_both(self):
        other = dict(self.sale, name="S2", grand_total=200)
        self.rows["A-12345"] = dict(self.row,cod=Decimal(200))
        first, second = compare([self.sale, other], self.rows)
        self.assertIn("Repeated",first["issue"])
        self.assertIn("COD mismatch",second["issue"])
        self.assertEqual(second["suggestions"],["A-12345"])

    def test_suffix_collision(self):
        self.rows["B-01234"] = self.row
        self.assertIn("Ambiguous",compare([self.sale],self.rows)[0]["issue"])

    def test_missing_is_only_suggestion(self):
        self.sale["custom_cn_number"] = None
        item = compare([self.sale],self.rows)[0]
        self.assertIsNone(item["cn"])
        self.assertEqual(item["suggestions"],["A-01234"])

    def test_no_reuse(self):
        other = dict(self.sale,name="S2",custom_cn_number=None)
        self.assertFalse(compare([self.sale, other], self.rows)[0]["suggestions"])

    def test_status_and_date(self):
        self.row.update(date="2026-01-03",status="Return Submitted")
        issue = compare([self.sale],self.rows)[0]["issue"]
        self.assertIn("Date mismatch",issue)
        self.assertIn("Check delivery",issue)

    def test_conflict(self):
        self.sale.update(custom_ec_cn="A-01234",custom_cn_number="00000")
        self.assertIn("conflict",compare([self.sale],self.rows)[0]["issue"])
