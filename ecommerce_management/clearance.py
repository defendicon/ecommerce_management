"""Historical clearance and cutover for past courier parcels.

Past parcels were often handled manually: some ERP entries are missing,
some orders were entered as walk-in or under another name, and payout
slips are the only proof of which parcels the courier has already paid
for. This module classifies every parcel in a booking file against the
CNs copied from those slips, so the open remainder is a short, explicit
list instead of a guess. It never creates invoices, payments or stock
movements; archiving only writes locked historical shipment records for
cleared parcels whose invoice is already fully paid in ERP.
"""
import csv
import io
import json
import re
from collections import Counter
from decimal import Decimal

import frappe
from frappe.utils import now_datetime

from .bulk import tax
from .legacy import as_day
from .review import money

# Mirrors statement.map_status; kept local so classification stays
# importable without the statement module's Frappe dependencies.
_CANONICAL = {
    "delivered": "Delivered",
    "return submitted": "Return Submitted",
    "moved to origin branch": "Moved to Origin Branch",
    "undelivered": "UnDelivered",
    "in transit": "In Transit",
    "out for delivery": "Out for Delivery",
    "booked": "Booked",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
}


def map_status(raw):
    text = " ".join(str(raw or "").split())
    return _CANONICAL.get(text.casefold(), text[:140])

CLASSES = (
    "cleared_delivered",
    "delivered_not_cleared",
    "zero_cod_delivered",
    "return_charges_cleared",
    "return_charges_open",
    "in_transit_or_other",
)

CLASS_LABELS = {
    "cleared_delivered": "Delivered and cleared on a slip",
    "delivered_not_cleared": "Delivered, COD not yet cleared",
    "zero_cod_delivered": "Delivered with zero COD",
    "return_charges_cleared": "Return, charges cleared on a slip",
    "return_charges_open": "Return, charges still open",
    "in_transit_or_other": "In transit or other status",
}

_CN_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,60}$")


def parse_cleared_cns(value):
    """Parse CNs pasted from payout slips.

    Accepts one CN per line, or comma/semicolon/space separated text, or
    a list. Duplicates are dropped, order is preserved.
    """
    if value is None:
        tokens = []
    elif isinstance(value, (list, tuple)):
        tokens = [str(item).strip() for item in value]
    elif isinstance(value, str):
        tokens = re.split(r"[\s,;]+", value.strip())
    else:
        raise ValueError("Paste the cleared CNs as text, one per line.")
    result, seen = [], set()
    for token in tokens:
        token = token.strip().strip("\"'")
        if not token:
            continue
        if not _CN_TOKEN.match(token):
            raise ValueError(f"Check the pasted CN: {token!r}. "
                             "Paste full CNs only, one per line.")
        if token not in seen:
            seen.add(token)
            result.append(token)
    if len(result) > 5000:
        raise ValueError("Paste at most 5,000 cleared CNs per run.")
    return result


def _is_return(status):
    text = status.casefold()
    return "return" in text or "origin" in text


def classify(rows, cleared, erp=None, *, cutover_date=None,
             calculate_tax=False, income_rate=0, sales_rate=0):
    """Classify every booking-file parcel against slip-cleared CNs.

    ``rows`` is the bookings() mapping CN -> date/status/cod/fee.
    ``erp`` optionally maps CN -> dict(invoice, invoice_outstanding,
    invoice_customer, other_customer, shipment, historical, ambiguous).
    A CN copied from a payout slip means the courier has paid that
    parcel: for delivered parcels the COD is cleared, and its delivery
    charges are treated as cleared too (they were either paid or cut
    on that or an earlier slip). Pure; no Frappe calls.
    """
    cleared = set(cleared or ())
    erp = erp or {}
    cutover = as_day(cutover_date) if cutover_date else None
    parcels, counts = [], Counter()
    totals = {key: Decimal(0) for key in (
        "cod_cleared", "cod_open", "charges_total", "charges_cleared",
        "charges_open", "return_charges_open", "return_charges_cleared")}
    for cn in sorted(rows, key=lambda c: (str(as_day(rows[c]["date"])), c)):
        row = rows[cn]
        status = map_status(row["status"])
        cod, fee = money(row["cod"]), money(row["fee"])
        is_cleared = cn in cleared
        if status == "Delivered" and cod > 0:
            klass = "cleared_delivered" if is_cleared else "delivered_not_cleared"
        elif status == "Delivered":
            klass = "zero_cod_delivered"
        elif _is_return(status):
            klass = "return_charges_cleared" if is_cleared else "return_charges_open"
        else:
            klass = "in_transit_or_other"
        counts[klass] += 1
        totals["charges_total"] += fee
        if is_cleared:
            totals["charges_cleared"] += fee
        else:
            totals["charges_open"] += fee
        if klass == "cleared_delivered":
            totals["cod_cleared"] += cod
        elif klass == "delivered_not_cleared":
            totals["cod_open"] += cod
        elif klass == "return_charges_open":
            totals["return_charges_open"] += fee
        elif klass == "return_charges_cleared":
            totals["return_charges_cleared"] += fee
        ref = erp.get(cn) or {}
        outstanding = ref.get("invoice_outstanding")
        invoice = ref.get("invoice") or ""
        parcels.append(dict(
            cn=cn, date=str(as_day(row["date"])), status=status,
            cod=str(cod.quantize(Decimal(".01"))), fee=str(fee.quantize(Decimal(".01"))), clearance_class=klass,
            cleared=is_cleared,
            after_cutover=bool(cutover and as_day(row["date"]) > cutover),
            invoice=invoice,
            invoice_state=("ambiguous" if ref.get("ambiguous") else
                           "missing" if not invoice else
                           "paid" if money(outstanding or 0) == 0 else "open"),
            invoice_outstanding="" if outstanding is None else str(money(outstanding).quantize(Decimal(".01"))),
            invoice_customer=ref.get("invoice_customer") or "",
            other_customer=bool(ref.get("other_customer")),
            shipment=ref.get("shipment") or "",
            historical=bool(ref.get("historical")),
        ))
    unknown = sorted(cleared - set(rows))
    result_totals = {key: str(value.quantize(Decimal(".01")))
                     for key, value in totals.items()}
    # Withholding on cleared COD is information only: it estimates what
    # the slips already deducted, it never posts anything.
    if calculate_tax:
        result_totals["withholding_income_estimate"] = str(
            tax(totals["cod_cleared"], income_rate or 0))
        result_totals["withholding_sales_estimate"] = str(
            tax(totals["cod_cleared"], sales_rate or 0))
    else:
        result_totals["withholding_income_estimate"] = ""
        result_totals["withholding_sales_estimate"] = ""
    return dict(
        parcels=parcels,
        counts={klass: counts.get(klass, 0) for klass in CLASSES},
        labels=CLASS_LABELS,
        totals=result_totals,
        unknown_cleared_cns=unknown,
        cleared_count=len(cleared),
        parcel_count=len(parcels),
        cutover_date=str(cutover) if cutover else "",
        open_cns={
            "delivered_not_cleared": [p["cn"] for p in parcels
                                      if p["clearance_class"] == "delivered_not_cleared"],
            "return_charges_open": [p["cn"] for p in parcels
                                    if p["clearance_class"] == "return_charges_open"],
        },
    )


def to_csv(parcels):
    """CN-level CSV export. No buyer name or phone, by design."""
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["CN", "Booking Date", "Status", "COD (PKR)",
                     "Delivery Charges (PKR)", "Clearance Class", "Cleared On Slip",
                     "Invoice", "Invoice State", "Invoice Outstanding (PKR)",
                     "Shipment", "Historical"])
    for parcel in parcels:
        writer.writerow([
            parcel["cn"], parcel["date"], parcel["status"], parcel["cod"],
            parcel["fee"], parcel["clearance_class"],
            "Yes" if parcel["cleared"] else "No", parcel["invoice"],
            parcel["invoice_state"], parcel["invoice_outstanding"],
            parcel["shipment"], "Yes" if parcel["historical"] else "No"])
    return stream.getvalue()


def _erp_refs(rows, cfg):
    """Cross-reference parcels to shipments and invoices already in ERP.

    Invoices are matched by full CN on the invoice or through an
    existing shipment, under any customer, so walk-in and other-name
    manual entries are found instead of reported missing.
    """
    ships = frappe.get_list(
        "EC Shipment", filters={"name": ["in", list(rows)]},
        fields=["name", "invoice", "terms", "historical_review"],
        limit_page_length=0)
    by_cn = {ship.name: ship for ship in ships}
    fields = ["name", "customer", "company", "grand_total",
              "outstanding_amount", "custom_ec_cn"]
    if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
        fields.append("custom_cn_number")
    or_filters = {"custom_ec_cn": ["in", list(rows)]}
    if "custom_cn_number" in fields:
        or_filters["custom_cn_number"] = ["in", list(rows)]
    shipment_invoices = [ship.invoice for ship in ships if ship.invoice]
    if shipment_invoices:
        or_filters["name"] = ["in", shipment_invoices]
    sales = frappe.get_list(
        "Sales Invoice",
        filters={"docstatus": 1, "is_return": 0, "company": cfg.company},
        or_filters=or_filters, fields=fields, limit_page_length=0)
    by_name = {sale.name: sale for sale in sales}
    by_ref = {}
    for sale in sales:
        for ref in (getattr(sale, "custom_ec_cn", None),
                    getattr(sale, "custom_cn_number", None)):
            ref = str(ref or "").strip()
            if ref in rows:
                by_ref.setdefault(ref, []).append(sale)
    refs = {}
    for cn in rows:
        ship = by_cn.get(cn)
        candidates = by_ref.get(cn, [])
        sale = by_name.get(ship.invoice) if ship and ship.invoice else None
        ambiguous = False
        if sale is None and len(candidates) == 1:
            sale = candidates[0]
        elif sale is None and len(candidates) > 1:
            ambiguous = True
        refs[cn] = dict(
            invoice=sale.name if sale else "",
            invoice_outstanding=(sale.outstanding_amount if sale else None),
            invoice_customer=sale.customer if sale else "",
            other_customer=bool(sale and sale.customer != cfg.customer),
            ambiguous=ambiguous,
            shipment=ship.name if ship else "",
            historical=bool(ship and (ship.historical_review
                                      or ship.terms == "Historical")),
        )
    return refs


def _run(review, cleared_cns, cutover_date):
    from .bulk_actions import _statement

    frappe.only_for(["Accounts Manager", "System Manager"])
    doc = frappe.get_doc("EC Booking Review", review)
    doc.check_permission("write")
    if not frappe.get_meta("EC Booking Review").has_field("clearance_summary"):
        frappe.throw("Run bench migrate first: clearance fields are missing.")
    rows = _statement(review, "PostEx")
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Complete EC Settings first.")
    try:
        cleared = parse_cleared_cns(cleared_cns)
        cutover = str(as_day(cutover_date)) if cutover_date else ""
    except ValueError as error:
        frappe.throw(str(error))
    courier = frappe.get_doc("EC Courier", "PostEx")
    result = classify(
        rows, cleared, _erp_refs(rows, cfg), cutover_date=cutover or None,
        calculate_tax=bool(getattr(courier, "calculate_tax", 0)),
        income_rate=getattr(courier, "income_rate", 0) or 0,
        sales_rate=getattr(courier, "sales_rate", 0) or 0)
    summary = {key: result[key] for key in
               ("counts", "totals", "unknown_cleared_cns", "cleared_count",
                "parcel_count", "cutover_date", "open_cns")}
    doc.db_set({
        "cutover_date": cutover or None,
        "cleared_cns": "\n".join(cleared),
        "clearance_summary": json.dumps(summary, indent=1, sort_keys=True),
        "clearance_run_on": now_datetime(),
    })
    result["csv"] = to_csv(result["parcels"])
    return doc, cfg, rows, result


@frappe.whitelist(methods=["POST"])
def run_clearance(review, cleared_cns, cutover_date=None):
    """Classify past parcels against slip CNs and save the summary."""
    _doc, _cfg, _rows, result = _run(review, cleared_cns, cutover_date)
    return result


@frappe.whitelist(methods=["POST"])
def archive_cleared(review, cleared_cns, cutover_date=None):
    """Archive cleared delivered parcels as locked historical shipments.

    Only parcels cleared on a slip, with a matched invoice under the
    configured Shopify customer that is already fully paid and equals
    the COD, are archived. Everything else is reported per parcel and
    left untouched: no invoice, payment or stock document is created,
    and historical shipments are excluded from settlement and cutting.
    Safe to re-run.
    """
    from .archive import IMPORT_CONTEXT

    frappe.has_permission("EC Shipment", ptype="create", throw=True)
    doc, cfg, _rows, result = _run(review, cleared_cns, cutover_date)
    outcomes = []
    for parcel in result["parcels"]:
        cn = parcel["cn"]
        if parcel["clearance_class"] != "cleared_delivered":
            continue
        if parcel["historical"]:
            outcomes.append(dict(cn=cn, result="already_archived"))
            continue
        if parcel["shipment"]:
            outcomes.append(dict(cn=cn, result="skipped_existing_shipment"))
            continue
        if not parcel["invoice"]:
            outcomes.append(dict(cn=cn, result="skipped_no_invoice",
                                 detail="Recorded in the clearance result only; "
                                        "no ERP document was created."))
            continue
        sale = frappe.get_doc("Sales Invoice", parcel["invoice"], for_update=True)
        sale.check_permission("read")
        if sale.customer != cfg.customer or sale.company != cfg.company:
            outcomes.append(dict(cn=cn, result="skipped_other_customer",
                                 invoice=sale.name))
            continue
        if sale.docstatus != 1 or sale.is_return or money(sale.outstanding_amount or 0):
            outcomes.append(dict(cn=cn, result="skipped_invoice_open",
                                 invoice=sale.name))
            continue
        if money(sale.grand_total) != money(parcel["cod"]):
            outcomes.append(dict(cn=cn, result="skipped_amount_mismatch",
                                 invoice=sale.name))
            continue
        if (frappe.db.exists("EC Shipment", {"tracking": cn})
                or frappe.db.exists("EC Shipment", {"invoice": sale.name})):
            outcomes.append(dict(cn=cn, result="skipped_existing_shipment",
                                 invoice=sale.name))
            continue
        shipment = frappe.new_doc("EC Shipment")
        shipment.update(dict(
            invoice=sale.name, tracking=cn, booking_date=parcel["date"],
            cod=float(parcel["cod"]), fee=float(parcel["fee"]),
            terms="Historical", courier="PostEx", historical_review=doc.name))
        shipment.flags.archive_token = IMPORT_CONTEXT
        shipment.insert()
        outcomes.append(dict(cn=cn, result="archived", invoice=sale.name))
    counts = Counter(outcome["result"] for outcome in outcomes)
    return dict(outcomes=outcomes, counts=dict(counts),
                classification={key: result[key] for key in
                                ("counts", "totals", "open_cns",
                                 "unknown_cleared_cns")})
