from types import SimpleNamespace as Row
from unittest import TestCase

from ecommerce_management.journal import check_fee


class Journal(TestCase):
    def test_shared_journal(self):
        journal = Row(docstatus=1, company="Co", accounts=[
            Row(account="Fee", debit=800, credit=0), Row(account="Fee", debit=0, credit=20),
            Row(account="Other", debit=900, credit=0)])
        check_fee(journal, "Co", "Fee", 280, [500])
        for args in [("Co", "Fee", 280.01, [500]), ("Co", "Fee", 0, []),
                     ("Co", "Missing", 1, []), ("Else", "Fee", 1, [])]:
            with self.assertRaises(ValueError):
                check_fee(journal, *args)
        for journal.docstatus in (0, 2):
            with self.assertRaises(ValueError):
                check_fee(journal, "Co", "Fee", 1, [])
