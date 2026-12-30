"""Transactional PKR receipts. Only explicit settlement submission posts a payment.

The handwritten lump cutting on a payout voucher (previous parcels' charges,
including returns) is allocated oldest-first across unpaid credit booking
charges, generating EC Cutting Line rows so it can post parcel-wise. A small
cash rounding difference within the EC Settings tolerance posts explicitly
to the rounding account; larger differences always block posting.
"""
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

import frappe
from frappe.utils import getdate

from .accounts import check_ledger
from .review import money, preview


def history(names, current):
    used, deducted = set(), defaultdict(Decimal)
    for kind in ("EC COD Line", "EC Cutting Line"):
        line = frappe.qb.DocType(kind)
        rows = (frappe.qb.from_(line).select(line.shipment, line.amount)
                .where((line.parenttype == "EC Settlement") & (line.docstatus == 1)
                       & ((line.parent != current) & line.shipment.isin(names))).for_update().run())
        for cn, amount in rows:
            if kind == "EC COD Line":
                used.add(cn)
            else:
                deducted[cn] += money(amount)
    return used, deducted


def allocate_lump(lump, charges):
    """Allocate a lump cutting FIFO. charges: (cn, booking_date, open_amount)."""
    remaining = money(lump)
    allocations = {}
    for cn, _day, open_amount in sorted(charges, key=lambda row: (str(row[1]), row[0])):
        if not remaining:
            break
        available = money(open_amount)
        if available <= 0:
            continue
        taken = min(available, remaining)
        allocations[cn] = taken
        remaining -= taken
    if remaining:
        raise ValueError("Handwritten cutting exceeds unpaid credit booking charges "
                         f"by PKR {remaining}. Check earlier payouts and booking fees.")
    return allocations


def _replace_auto_cuttings(doc, allocations):
    doc.cuttings = [row for row in doc.cuttings if not getattr(row, "auto_allocated", 0)]
    for cn, amount in allocations.items():
        row = dict(shipment=cn, amount=float(amount), auto_allocated=1)
        if hasattr(doc, "append"):
            doc.append("cuttings", row)
        else:
            doc.cuttings.append(SimpleNamespace(**row))


def validate_rate(value, label):
    """A withholding percentage must be a number between 0 and 100.

    0% is legitimate: a courier may withhold nothing, or only one of
    the two taxes. Rates are copied from EC Courier and may be
    overridden on the settlement when a voucher differs.
    """
    if value in (None, ""):
        return Decimal(0)
    try:
        rate = money(value)
    except (ValueError, ArithmeticError):
        frappe.throw(f"{label} must be a percentage between 0 and 100.")
    if rate < 0 or rate > 100:
        frappe.throw(f"{label} must be between 0 and 100 percent; got {rate}.")
    return rate


def calculate(doc):
    validate_rate(getattr(doc, "income_rate", None),
                  "Withholding Income Tax Rate")
    validate_rate(getattr(doc, "sales_rate", None),
                  "Withholding Sales Tax Rate")
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Complete EC Settings first.")
    posting = doc.docstatus == 1
    doc.payment_id = (doc.payment_id or "").strip()
    if not doc.payment_id or not doc.collections:
        frappe.throw("Enter a courier payment ID and collections.")
    if posting:
        company = frappe.get_doc("Company", cfg.company, for_update=True)
        if company.default_currency != "PKR":
            frappe.throw("Only PKR companies are supported.")
        other = frappe.db.get_value("EC Settlement", {"payment_id": doc.payment_id, "courier": doc.courier,
                                    "docstatus": 1, "name": ["!=", doc.name]}, "name", for_update=True)
        if other:
            frappe.throw("Payment ID already submitted.")
    manual = [row for row in doc.cuttings if not getattr(row, "auto_allocated", 0)]
    try:
        lump = money(getattr(doc, "voucher_cutting", 0) or 0)
    except ValueError as error:
        frappe.throw(str(error))
    if lump and manual:
        frappe.throw("Use either the handwritten total cutting or individual cuttings, not both.")
    names = {r.shipment for r in [*doc.collections, *manual]}
    candidates = []
    if lump:
        rows = frappe.get_list(
            "EC Shipment",
            filters={"courier": doc.courier, "terms": "Credit",
                     "booking_date": ["<=", doc.posting_date]},
            fields=["name", "booking_date", "historical_review"],
            order_by="booking_date asc, creation asc", limit_page_length=5001)
        if len(rows) > 5000:
            frappe.throw("Too many open credit bookings to allocate cutting. Review older payouts first.")
        candidates = [row.name for row in rows if not row.historical_review]
        names.update(candidates)
    shipments = {}
    for cn in sorted(names):
        shipment = frappe.get_doc("EC Shipment", cn, for_update=posting)
        shipment.check_permission("read")
        if not doc.courier or shipment.courier != doc.courier:
            frappe.throw("Collections and cuttings must belong to the selected courier.")
        if getattr(shipment, "historical_review", None) or shipment.terms == "Historical":
            frappe.throw("Historical shipments cannot be collected or charged again.")
        shipments[cn] = shipment
    used, deducted = history(sorted(names), doc.name)
    report, credit, sales = {}, {}, {}
    for cn, shipment in shipments.items():
        sale = frappe.get_doc("Sales Invoice", shipment.invoice, for_update=posting)
        sale.check_permission("read")
        if (sale.company != cfg.company or sale.customer != cfg.customer or sale.currency != "PKR"
                or sale.is_return or sale.custom_ec_cn != cn
                or getdate(shipment.booking_date) > getdate(doc.posting_date)):
            frappe.throw("Invalid booking, invoice or settlement date.")
        sales[cn] = sale
        report[cn] = {"status": shipment.status, "cod": shipment.cod}
        if shipment.terms == "Credit":
            credit[cn] = money(shipment.fee) - deducted[cn]
    selected, allocations = [], {}
    for row in doc.collections:
        cn = row.shipment
        shipment, sale = shipments[cn], sales[cn]
        if (sale.docstatus != 1 or shipment.return_received or shipment.sync_error
                or getdate(sale.posting_date) > getdate(doc.posting_date)
                or money(sale.outstanding_amount) != money(shipment.cod)):
            frappe.throw("Verify delivery, return status and full invoice outstanding.")
        row.invoice, row.amount = sale.name, shipment.cod
        selected.append(cn)
    for row in manual:
        if row.shipment in allocations or not money(row.amount):
            frappe.throw("Use one positive cutting per shipment.")
        allocations[row.shipment] = row.amount
    from .bulk import tax
    try:
        if lump:
            allocations = allocate_lump(
                lump, [(cn, shipments[cn].booking_date, credit.get(cn, Decimal(0)))
                       for cn in candidates])
            _replace_auto_cuttings(doc, allocations)
        if getattr(doc, "calculate_tax", 0):
            gross = sum(money(report[cn]["cod"]) for cn in selected)
            doc.income_wh = float(tax(gross, doc.income_rate or 0))
            doc.sales_wh = float(tax(gross, doc.sales_rate or 0))
        totals = preview(report, selected, used, credit, allocations, doc.income_wh or 0,
                         doc.sales_wh or 0, doc.received)
    except ValueError as error:
        frappe.throw(str(error))
    tolerance = getattr(cfg, "rounding_tolerance", None)
    tolerance = money(5 if tolerance is None else tolerance)
    difference = totals["difference"]
    for key, value in totals.items():
        doc.set(key, float(value))
    doc.set("rounding", float(difference) if abs(difference) <= tolerance else 0)
    if posting:
        if totals["expected"] <= 0:
            frappe.throw("Expected receipt must be positive.")
        if difference and abs(difference) > tolerance:
            frappe.throw("Actual receipt does not match the expected receipt. "
                         f"Difference PKR {difference} exceeds the rounding tolerance.")
        if difference and not getattr(cfg, "rounding_account", None):
            frappe.throw("Set a rounding account in EC Settings to post the "
                         f"PKR {difference} cash difference.")
        if len({sales[cn].debit_to for cn in selected}) != 1:
            frappe.throw("Use one receivable account per voucher.")
    return cfg, sales[selected[0]].debit_to


def post(doc):
    if frappe.get_single("EC Settings").enable_cod_posting != 1:
        frappe.throw("Payment posting is disabled in EC Settings. Save as draft.")
    cfg, debtors = calculate(doc)
    courier = frappe.get_doc("EC Courier", doc.courier)
    courier.check_permission("read")
    receipt = frappe.get_doc("Account", courier.receipt_account or cfg.receipt_account)
    try:
        check_ledger("receipt_account", receipt, cfg.company)
    except ValueError as error:
        frappe.throw(str(error))
    pe = frappe.new_doc("Payment Entry")
    pe.update(dict(company=cfg.company, payment_type="Receive", party_type="Customer",
                   party=cfg.customer, posting_date=doc.posting_date, reference_no=doc.payment_id,
                   reference_date=doc.posting_date, paid_from=debtors, paid_to=receipt.name,
                   paid_amount=doc.received, received_amount=doc.received,
                   source_exchange_rate=1, target_exchange_rate=1, cost_center=cfg.cost_center))
    for account in (debtors, receipt.name):
        if frappe.db.get_value("Account", account, "account_currency") != "PKR":
            frappe.throw("Receipt and receivable accounts must use PKR.")
    for row in doc.collections:
        pe.append("references", dict(reference_doctype="Sales Invoice",
                                     reference_name=row.invoice, allocated_amount=row.amount))
    deductions = [(field, amount) for field, amount in
                  (("income_wh_account", doc.income_wh),
                   ("sales_wh_account", doc.sales_wh), ("booking_account", doc.cutting))
                  if amount]
    rounding = Decimal(str(getattr(doc, "rounding", 0) or 0))
    if rounding:
        deductions.append(("rounding_account", float(-rounding)))
    for field, amount in deductions:
        if field == "rounding_account":
            account = cfg.rounding_account
        else:
            account = courier.get(field)
            if not account and doc.courier == "PostEx":
                account = getattr(cfg, field)
        if not account:
            frappe.throw("Configure deduction accounts on the selected EC Courier.")
        ledger = frappe.get_doc("Account", account)
        try:
            check_ledger(field, ledger, cfg.company)
        except ValueError as error:
            frappe.throw(str(error))
        pe.append("deductions", dict(account=account, cost_center=cfg.cost_center, amount=amount))
    pe.insert()
    if (pe.difference_amount or pe.unallocated_amount or money(pe.total_allocated_amount) != money(doc.gross)
            or money(pe.received_amount) != money(doc.received)):
        frappe.throw("ERPNext allocation mismatch. No receipt saved.")
    pe.submit()
    doc.db_set("payment_entry", pe.name)


def guard_cancel(doc, method=None):
    linked = frappe.db.get_value("EC Settlement", {"payment_entry": doc.name, "docstatus": 1}, "name")
    if linked:
        frappe.throw("Cancel the EC Settlement to reverse its payment.")
