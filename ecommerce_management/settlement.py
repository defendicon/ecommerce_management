"""Transactional PKR receipts. Only explicit settlement submission posts a payment."""
from collections import defaultdict
from decimal import Decimal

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


def calculate(doc):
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
    names = sorted({r.shipment for r in [*doc.collections, *doc.cuttings]})
    shipments = {}
    for cn in names:
        shipment = frappe.get_doc("EC Shipment", cn, for_update=posting)
        shipment.check_permission("read")
        if not doc.courier or shipment.courier != doc.courier:
            frappe.throw("Collections and cuttings must belong to the selected courier.")
        if getattr(shipment, "historical_review", None) or shipment.terms == "Historical":
            frappe.throw("Historical shipments cannot be collected or charged again.")
        shipments[cn] = shipment
    used, deducted = history(names, doc.name)
    report, credit, sales = {}, {}, {}
    for cn, shipment in shipments.items():
        sale = frappe.get_doc("Sales Invoice", shipment.invoice, for_update=posting)
        sale.check_permission("read")
        if (sale.company != cfg.company or sale.customer != cfg.customer or sale.currency != "PKR"
                or sale.docstatus != 1 or sale.is_return or sale.custom_ec_cn != cn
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
        if (shipment.return_received or shipment.sync_error or getdate(sale.posting_date) > getdate(doc.posting_date)
                or money(sale.outstanding_amount) != money(shipment.cod)):
            frappe.throw("Verify delivery, return status and full invoice outstanding.")
        row.invoice, row.amount = sale.name, shipment.cod
        selected.append(cn)
    for row in doc.cuttings:
        if row.shipment in allocations or not money(row.amount):
            frappe.throw("Use one positive cutting per shipment.")
        allocations[row.shipment] = row.amount
    from .bulk import tax
    try:
        lump = money(getattr(doc, "voucher_cutting", 0) or 0)
        if lump and (allocations or posting):
            frappe.throw("Use total cutting only in drafts without individual fee allocations.")
        if getattr(doc, "calculate_tax", 0):
            gross = sum(money(report[cn]["cod"]) for cn in selected)
            doc.income_wh = float(tax(gross, doc.income_rate or 0))
            doc.sales_wh = float(tax(gross, doc.sales_rate or 0))
        totals = preview(report, selected, used, credit, allocations, doc.income_wh or 0,
                         doc.sales_wh or 0, doc.received)
        if lump:
            if lump > totals["expected"]:
                raise ValueError("Cutting exceeds remaining COD.")
            totals["cutting"] = lump
            totals["expected"] -= lump
            totals["difference"] += lump
    except ValueError as exc:
        frappe.throw(str(exc))
    for key, value in totals.items():
        doc.set(key, float(value))
    if posting and (totals["difference"] or not totals["expected"]):
        frappe.throw("Actual receipt must match a positive expected receipt.")
    if posting and len({sales[cn].debit_to for cn in selected}) != 1:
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
    for field, amount in (("income_wh_account", doc.income_wh),
                          ("sales_wh_account", doc.sales_wh), ("booking_account", doc.cutting)):
        if amount:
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
