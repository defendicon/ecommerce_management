"""Validation shared by EC Settings and the settlement posting path."""

RECEIPT = "receipt_account"
DEDUCTIONS = ("booking_account", "income_wh_account", "sales_wh_account", "rounding_account")


def check_ledger(field, account, company):
    if field not in (RECEIPT, *DEDUCTIONS):
        raise ValueError("Unknown account purpose.")
    if account.company != company or account.account_currency != "PKR":
        raise ValueError("Select a PKR account for the configured company.")
    if account.disabled or account.is_group:
        raise ValueError("Select an enabled ledger, not an account group.")
    if field == RECEIPT:
        if account.account_type not in ("Bank", "Cash"):
            raise ValueError("Choose a Cash or Bank receipt account.")
    elif account.account_type in ("Bank", "Cash", "Payable", "Receivable"):
        raise ValueError("Cash, bank and party ledgers cannot be used for deductions.")


def validate_settings(doc, get_doc):
    if get_doc("Company", doc.company).default_currency != "PKR":
        raise ValueError("This version requires a PKR company.")
    center = get_doc("Cost Center", doc.cost_center)
    if center.company != doc.company or center.is_group or center.disabled:
        raise ValueError("Select an active leaf cost center for the configured company.")
    if get_doc("Customer", doc.customer).disabled:
        raise ValueError("Select an active customer.")
    for field in (RECEIPT, *DEDUCTIONS):
        name = doc.get(field)
        if name:
            account = get_doc("Account", name)
            account.check_permission("read")
            check_ledger(field, account, doc.company)
