from decimal import Decimal

from .review import money


def check_fee(journal, company, account, fee, linked):
    if journal.docstatus != 1 or journal.company != company:
        raise ValueError("Select a submitted Journal Entry for this company.")
    if not account or not money(fee):
        raise ValueError("Check the courier booking ledger and positive fee.")
    debit = sum((money(r.debit or 0) - money(r.credit or 0)
                 for r in journal.accounts if r.account == account), Decimal(0))
    if money(fee) + sum(map(money, linked)) > debit:
        raise ValueError("Linked fees would exceed the booking ledger debit on this journal.")
