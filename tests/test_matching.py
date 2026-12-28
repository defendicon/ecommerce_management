import unittest
from types import SimpleNamespace as Row
from datetime import date, timedelta

from ecommerce_management.matching import match


class Preview(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 1, 5)
        self.ship = Row(invoice="INV", status="Delivered", sync_error=0, cod=200,
                        return_received=0, booking_date=self.day)
        self.sale = Row(name="INV", posting_date=self.day, outstanding_amount=200,
                        custom_ec_cn="00001", custom_ec_buyer="Sample")

    def run_scan(self, names=("00001",), paid=()):
        return match(names, {"00001": self.ship}, {"INV": self.sale}, paid, self.day)

    def test_mixed(self):
        ok, duplicate, missing = self.run_scan(["00001","00001","00002"])
        self.assertEqual(ok, dict(shipment="00001", invoice="INV", buyer="Sample", amount=200))
        for row in (duplicate, missing):
            self.assertIn("issue", row)
            self.assertNotIn("buyer", row)

    def test_paid(self):
        self.assertIn("issue", self.run_scan(paid={"00001"})[0])

    def test_blocks(self):
        for obj, key, value in [
            (self.ship, "return_received", 1), (self.ship, "status", "UnDelivered"),
            (self.ship, "sync_error", 1), (self.ship, "cod", 0),
            (self.sale, "custom_ec_cn", "OTHER"), (self.sale, "outstanding_amount", 100),
            (self.sale, "outstanding_amount", 0), (self.ship, "booking_date", self.day + timedelta(days=1))
        ]:
            with self.subTest(key=key):
                old = getattr(obj, key)
                setattr(obj, key, value)
                self.assertIn("issue", self.run_scan()[0])
                setattr(obj, key, old)
