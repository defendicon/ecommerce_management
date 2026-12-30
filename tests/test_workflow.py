"""Exercise the posting policy with a fake ERP. Real GL tests require a bench."""
import importlib.util
import sys
import unittest
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from openpyxl import Workbook
from io import BytesIO
from ecommerce_management.review import HEADERS, bookings


class Voucher(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        spec = importlib.util.spec_from_file_location("ecommerce_management.test_policy",
            Path(__file__).parents[1] / "ecommerce_management/settlement.py")
        self.m = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe": self.db, "frappe.utils": NS(getdate=lambda d: d)}):
            spec.loader.exec_module(self.m)
        self.db.throw.side_effect = ValueError
        self.db.get_single.return_value = NS(enable_cod_posting=1, company="Co", customer="Shop", receipt_account="Cash",
            income_wh_account="IT", sales_wh_account="ST", booking_account="Fee", cost_center="HQ")
        self.db.db.get_value.side_effect = lambda dt, *a, **kw: "PKR" if dt == "Account" else None
        self.docs = {("EC Courier", "PostEx"): NS(receipt_account=None, check_permission=MagicMock(),
                     get=lambda key: None), ("Company", "Co"): NS(default_currency="PKR")}
        for name in ("Cash", "IT", "ST", "Fee"):
            self.docs["Account", name] = NS(name=name, disabled=0, is_group=0, account_currency="PKR", company="Co",
                                            account_type="Cash" if name=="Cash" else "")
        for cn in ("A", "B", "C"):
            self.docs["EC Shipment", cn] = NS(courier="PostEx", invoice=cn, cod=500, fee=200, terms="Credit",
                booking_date=1, status="Delivered" if cn!="C" else "Return Submitted",
                check_permission=MagicMock(), return_received=False, sync_error=False)
            self.docs["Sales Invoice", cn] = NS(company="Co", customer="Shop", currency="PKR",
                is_return=False, docstatus=1, custom_ec_cn=cn, posting_date=1, name=cn,
                debit_to="Debtors", outstanding_amount=500, check_permission=MagicMock())
        self.db.get_doc.side_effect = lambda dt, name, **kw: self.docs[dt, name]
        self.used, self.cuts = set(), defaultdict(Decimal)
        self.m.history = MagicMock(return_value=(self.used, self.cuts))
        self.doc = NS(courier="PostEx", name="SET1", payment_id="V1", posting_date=2, docstatus=1,
                      collections=[NS(shipment="A"), NS(shipment="B")],
                      cuttings=[NS(shipment="C", amount=180)], income_wh=20, sales_wh=20,
                      received=780, db_set=MagicMock())
        self.doc.set = lambda k,v: setattr(self.doc,k,v)
        self.pe = self.db.new_doc.return_value
        self.pe.difference_amount = self.pe.unallocated_amount = 0
        self.pe.total_allocated_amount = 1000
        self.pe.received_amount = 780

    def test_posting_off(self):
        self.db.get_single.return_value.enable_cod_posting = 0
        self.reject()
        self.db.new_doc.assert_not_called()
        self.doc.docstatus = 0
        self.m.calculate(self.doc)
        self.assertEqual(self.doc.expected, 780)

    def test_lump_cutting_allocates_and_posts(self):
        self.db.get_list.return_value = [NS(name=cn, booking_date=1, historical_review=None)
                                         for cn in ("A", "B", "C")]
        self.doc.docstatus = 0
        self.doc.cuttings = []
        self.doc.voucher_cutting = 180
        self.doc.calculate_tax = 1
        self.doc.income_rate = self.doc.sales_rate = 2
        self.doc.income_wh = self.doc.sales_wh = 0
        self.m.calculate(self.doc)
        self.assertEqual((self.doc.expected, self.doc.difference, self.doc.income_wh,
                          self.doc.sales_wh, self.doc.cutting), (780, 0, 20, 20, 180))
        self.assertEqual([(row.shipment, row.amount, row.auto_allocated)
                          for row in self.doc.cuttings], [("A", 180.0, 1)])
        self.doc.docstatus = 1
        self.m.post(self.doc)
        self.pe.submit.assert_called_once()

    def test_double_cutting(self):
        self.doc.docstatus = 0
        self.doc.voucher_cutting = 180
        with self.assertRaises(ValueError):
            self.m.calculate(self.doc)

    def test_bulk(self):
        self.m.post(self.doc)
        self.m.history.assert_called_once_with(["A", "B", "C"], "SET1")
        self.assertEqual(self.pe.update.call_args.args[0]["paid_amount"], 780)
        self.assertEqual([c.args[1].get("amount") for c in self.pe.append.call_args_list],
                         [None, None, 20, 20, 180])
        self.pe.submit.assert_called_once()

    def reject(self):
        with self.assertRaises(ValueError):
            self.m.post(self.doc)
        self.pe.submit.assert_not_called()

    def test_other_courier_cutting(self):
        self.docs["EC Shipment", "C"].courier = "TCS"
        self.reject()

    def test_other_courier_collection(self):
        self.docs["EC Shipment", "A"].courier = "TCS"
        self.reject()

    def test_tcs_does_not_inherit_postex_tax(self):
        self.doc.courier = "TCS"
        for cn in "ABC":
            self.docs["EC Shipment", cn].courier = "TCS"
        self.docs["EC Courier", "TCS"] = self.docs["EC Courier", "PostEx"]
        self.reject()
        self.docs["EC Courier", "TCS"].get = dict(income_wh_account="ST", sales_wh_account="IT",
                                                 booking_account="Fee").get
        self.m.post(self.doc)
        self.assertEqual(self.pe.append.call_args_list[-3].args[1]["account"], "ST")
        self.pe.submit.assert_called_once()

    def test_returned(self):
        self.docs["EC Shipment","B"].return_received = True
        self.reject()

    def test_credit_exhausted(self):
        self.cuts["C"] = Decimal(21)
        self.reject()

    def test_duplicate_payment(self):
        self.used.add("B")
        self.reject()

    def test_duplicate_voucher(self):
        self.db.db.get_value.side_effect = None
        self.db.db.get_value.return_value = "SET0"
        self.reject()

    def test_short_cash(self):
        self.doc.received = 779
        self.reject()

    def test_partial_payment(self):
        self.docs["Sales Invoice","B"].outstanding_amount = 20
        self.reject()

    def test_cross_company(self):
        self.docs["Sales Invoice","C"].company = "Other"
        self.reject()

    def test_no_historical_cutting(self):
        self.docs["EC Shipment","C"].historical_review = "R"
        self.reject()

    def test_no_historical_payment(self):
        self.docs["EC Shipment","A"].terms = "Historical"
        self.reject()

    def test_already_accounted_fee(self):
        self.docs["EC Shipment","C"].terms = "Already Accounted"
        self.reject()

    def test_already_accounted_cod(self):
        self.docs["EC Shipment","A"].terms = "Already Accounted"
        self.m.post(self.doc)
        self.pe.submit.assert_called_once()

    def test_cash_fee(self):
        self.docs["EC Shipment","C"].terms = "Paid at booking"
        self.reject()

    def test_accounting_mismatch(self):
        self.pe.unallocated_amount = 1
        self.reject()

    def test_cancel_directly(self):
        self.db.db.get_value.side_effect = None
        self.db.db.get_value.return_value = "SET1"
        with self.assertRaises(ValueError):
            self.m.guard_cancel(self.pe)


class Excel(unittest.TestCase):
    def test_booking(self):
        wb = Workbook()
        wb.active.append(HEADERS)
        row = ["", "000-01", "", "", "", "", "0", "Return Submitted", "Refused", "25.55"]
        wb.active.append(row)
        data = BytesIO()
        wb.save(data)
        self.assertEqual(bookings(data)["000-01"]["fee"], Decimal("25.55"))
        wb.active.append(row)
        data = BytesIO()
        wb.save(data)
        with self.assertRaises(ValueError):
            bookings(data)
