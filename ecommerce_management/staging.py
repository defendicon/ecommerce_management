"""Opt-in round trip test for disposable, isolated PKR test sites only."""
import frappe
from .review import money


def round_trip(draft):
    if not (frappe.conf.get("allow_tests") and frappe.conf.get("ec_disposable_site") == frappe.local.site):
        raise RuntimeError("Requires a disposable test site and explicit site-name opt-in")
    frappe.only_for("System Manager")
    doc = frappe.get_doc("EC Settlement", draft)
    if doc.docstatus != 0 or len(doc.collections) < 2 or not doc.cuttings:
        raise ValueError("Prepare a balanced draft with multiple test sales and a credit fee")
    frappe.db.savepoint("ec_test")
    try:
        doc.submit()
        pe = frappe.get_doc("Payment Entry", doc.payment_entry)
        if pe.docstatus != 1 or pe.difference_amount or pe.unallocated_amount:
            raise AssertionError("Receipt did not balance")
        gl = frappe.get_all("GL Entry", filters={"voucher_type": "Payment Entry",
                            "voucher_no": pe.name, "is_cancelled": 0}, fields=["account","debit","credit"])
        if not gl or sum(money(x.debit) - money(x.credit) for x in gl):
            raise AssertionError("Unbalanced GL")
        if sum(money(x.debit) for x in gl if x.account == pe.paid_to) != money(doc.received):
            raise AssertionError("Receipt account mismatch")
        for row in doc.collections:
            if frappe.db.get_value("Sales Invoice", row.invoice, "outstanding_amount") != 0:
                raise AssertionError("Uncleared invoice")
        doc.reload()
        doc.cancel()
        if frappe.db.get_value("Payment Entry", pe.name, "docstatus") != 2:
            raise AssertionError("Receipt still active")
        for row in doc.collections:
            if money(frappe.db.get_value("Sales Invoice", row.invoice, "outstanding_amount")) != money(row.amount):
                raise AssertionError("Outstanding not restored")
        return "Receipt, ledger and cancellation checks passed"
    finally:
        frappe.db.rollback(save_point="ec_test")
