import unittest
from unittest.mock import patch
from decimal import Decimal
from ecommerce_management.review import preview
from ecommerce_management.tracking import lookup


class TestCOD(unittest.TestCase):
    def setUp(self):
        self.args = dict(report={"A": dict(status="Delivered", cod=1000)}, selected=["A"],
                         settled=set(), open_credit={"B": 180}, allocations={"B": 180},
                         income_wh=20, sales_wh=20, received="779.50")

    def test_other_booking(self):
        self.assertEqual(preview(**self.args)["difference"], Decimal("-0.50"))

    def test_rejections(self):
        for change in [dict(selected=["A", "A"]), dict(settled={"A"}),
                       dict(open_credit={}), dict(allocations={"B": 181}),
                       dict(report={"A": dict(status="Return Submitted", cod=1000)}),
                       dict(report={"A": dict(status="Delivered", cod=0)})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview(**(self.args | change))

    @patch("ecommerce_management.tracking.HTTPSConnection")
    def test_match(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"statusCode":"200","dist":{"trackingNumber":"00001","transactionStatus":"Delivered"}}'
        self.assertEqual(lookup("00001", "test", "/track/{cn}"), "Delivered")
        with self.assertRaises(ValueError):
            lookup("00002", "test", "/track/{cn}")
