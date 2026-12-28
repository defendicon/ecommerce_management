from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock

from ecommerce_management.accounts import check_ledger, validate_settings


class AccountSetup(TestCase):
    def setUp(self):
        self.ledger = Obj(company="Co", account_currency="PKR", is_group=0, disabled=0,
                          account_type="Cash", check_permission=Mock())
        self.cfg = Obj(company="Co", cost_center="Main", customer="Shop",
                       get={"receipt_account": "Cash"}.get)
        self.docs = {"Account": self.ledger, "Cost Center": Obj(company="Co", is_group=0, disabled=0),
                     "Company": Obj(default_currency="PKR"), "Customer": Obj(disabled=0)}

    def validate(self):
        validate_settings(self.cfg, lambda kind, name: self.docs[kind])

    def test_reuse_receipt_without_tax_mapping(self):
        self.validate()
        self.ledger.check_permission.assert_called_once_with("read")

    def test_group_disabled_currency_company(self):
        for key, bad in (("company","Other"), ("is_group",1), ("disabled",1), ("account_currency","USD")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_ledger("receipt_account", Obj(**{**vars(self.ledger),key:bad}), "Co")

    def test_deduction(self):
        for kind in ("Cash","Bank","Payable","Receivable"):
            self.ledger.account_type = kind
            with self.assertRaises(ValueError):
                check_ledger("booking_account", self.ledger, "Co")
        self.ledger.account_type = "Expense Account"
        check_ledger("booking_account", self.ledger, "Co")
        with self.assertRaises(ValueError):
            self.validate()

    def test_center(self):
        self.docs["Cost Center"].company = "Other"
        with self.assertRaises(ValueError):
            self.validate()

    def test_customer(self):
        self.docs["Customer"].disabled = 1
        with self.assertRaises(ValueError):
            self.validate()
