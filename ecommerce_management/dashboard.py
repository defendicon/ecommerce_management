"""Ecommerce dashboard statistics.

One bounded aggregate endpoint feeds the ``ec-dashboard`` desk page, so
opening the app shows the money picture (COD still to receive, charges
still open, returns, pending dispatch) instead of plain shortcuts.

Rules mirrored from settlement/clearance so the numbers agree with the
rest of the app:

* Historical shipments never count; they are closed past parcels.
* A delivered parcel is settled only when a submitted EC Settlement
  collection line references it.
* Open delivery charges are credit-terms fees minus cutting already
  deducted on submitted settlements (returns included).
* Everything is scoped to the company/customer in EC Settings through
  the linked Sales Invoice / Sales Order.

Aggregation happens in SQL (grouped rows, no per-parcel queries); the
pure helpers below turn those grouped rows into KPIs and are unit
tested without a bench.
"""
import json
from collections import Counter
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.utils import getdate, nowdate

from .clearance import map_status
from .review import money

RETURN_WORDS = ("return", "origin")
TRANSIT_STATUSES = {"", "Booked", "In Transit", "Out for Delivery"}


def _is_return(status):
    text = status.casefold()
    return any(word in text for word in RETURN_WORDS)


def summarize_shipments(rows):
    """KPIs from grouped shipment rows.

    Each row: status, terms, settled (0/1), return_received (0/1),
    count, cod, fee, deducted, count_week, count_month (booked in the
    last 7 / 30 days). Money values may be Decimal/str/float.
    """
    kpi = {
        "cod_to_receive": Decimal(0), "cod_to_receive_count": 0,
        "charges_open": Decimal(0), "charges_open_count": 0,
        "returns_open_count": 0, "returns_open_charges": Decimal(0),
        "in_transit_count": 0, "in_transit_cod": Decimal(0),
        "delivered_week": 0, "delivered_month": 0,
        "delivered_count": 0, "shipments_total": 0,
    }
    by_status = Counter()
    for row in rows or []:
        status = map_status(row.get("status"))
        count = int(row.get("count") or 0)
        cod, fee = money(row.get("cod") or 0), money(row.get("fee") or 0)
        deducted = money(row.get("deducted") or 0)
        settled = bool(row.get("settled"))
        returned = bool(row.get("return_received")) or _is_return(status)
        by_status[status or "Booked"] += count
        kpi["shipments_total"] += count
        if status == "Delivered" and not returned:
            kpi["delivered_count"] += count
            kpi["delivered_week"] += int(row.get("count_week") or 0)
            kpi["delivered_month"] += int(row.get("count_month") or 0)
            if not settled and cod > 0:
                kpi["cod_to_receive"] += cod
                kpi["cod_to_receive_count"] += count
        if status in TRANSIT_STATUSES and not returned:
            kpi["in_transit_count"] += count
            kpi["in_transit_cod"] += cod
        if row.get("terms") == "Credit":
            open_fee = fee - deducted
            if open_fee > 0:
                kpi["charges_open"] += open_fee
                kpi["charges_open_count"] += count
                if returned:
                    kpi["returns_open_count"] += count
                    kpi["returns_open_charges"] += open_fee
    kpi["by_status"] = [
        {"status": status, "count": count}
        for status, count in sorted(by_status.items(),
                                     key=lambda item: (-item[1], item[0]))]
    return kpi


def summarize_settlements(rows):
    """rows: docstatus, count, gross, received, gross_month, received_month."""
    result = {"draft_count": 0, "submitted_count": 0,
              "collected_month_gross": Decimal(0),
              "collected_month_received": Decimal(0),
              "collected_month_count": 0}
    for row in rows or []:
        if int(row.get("docstatus") or 0) == 0:
            result["draft_count"] += int(row.get("count") or 0)
        elif int(row.get("docstatus") or 0) == 1:
            result["submitted_count"] += int(row.get("count") or 0)
            result["collected_month_gross"] += money(row.get("gross_month") or 0)
            result["collected_month_received"] += money(
                row.get("received_month") or 0)
            result["collected_month_count"] += int(row.get("count_month") or 0)
    return result


def week_buckets(today, weeks=8):
    """Monday-start week buckets ending with the current week, oldest first."""
    today = getdate(today)
    monday = today - timedelta(days=today.weekday())
    return [monday - timedelta(weeks=offset)
            for offset in range(weeks - 1, -1, -1)]


def trend(shipment_days, settlement_days, today, weeks=8):
    """8-week delivered vs returns counts and COD collected (gross).

    shipment_days: rows of day, status, count (booking date).
    settlement_days: rows of day, gross (posting date, submitted only).
    """
    buckets = week_buckets(today, weeks)
    index = {start: i for i, start in enumerate(buckets)}
    series = [{"week_start": str(start), "label": start.strftime("%d %b"),
               "delivered": 0, "returns": 0, "collected": Decimal(0)}
              for start in buckets]

    def slot(day):
        day = getdate(day)
        return index.get(day - timedelta(days=day.weekday()))

    for row in shipment_days or []:
        i = slot(row["day"])
        if i is None:
            continue
        status = map_status(row.get("status"))
        if status == "Delivered":
            series[i]["delivered"] += int(row.get("count") or 0)
        elif _is_return(status):
            series[i]["returns"] += int(row.get("count") or 0)
    for row in settlement_days or []:
        i = slot(row["day"])
        if i is not None:
            series[i]["collected"] += money(row.get("gross") or 0)
    return series


def clearance_opening(summary_text):
    """Opening balances from the latest saved clearance summary, or None."""
    if not summary_text:
        return None
    try:
        summary = json.loads(summary_text)
        totals, counts = summary.get("totals") or {}, summary.get("counts") or {}
        return {
            "cod_open": money(totals.get("cod_open") or 0),
            "charges_open": money(totals.get("charges_open") or 0),
            "return_charges_open": money(totals.get("return_charges_open") or 0),
            "cod_cleared": money(totals.get("cod_cleared") or 0),
            "delivered_not_cleared": int(counts.get("delivered_not_cleared") or 0),
            "return_charges_open_count": int(counts.get("return_charges_open") or 0),
            "cutover_date": summary.get("cutover_date") or "",
        }
    except (ValueError, TypeError, AttributeError):
        return None


def headline_kpis(kpi, clearance):
    """Headline COD/charges including the historical opening balance.

    Live shipments exclude historical parcels, so the clearance opening
    balance (delivered COD not yet paid, charges not yet cut) is added
    on top and labelled by the page; without it a freshly cleared store
    would show headline zeros while money is still open. Re-run
    Historical Clearance once those opening parcels settle so the
    opening part drops away instead of double counting.
    """
    opening_cod = money((clearance or {}).get("cod_open") or 0)
    opening_charges = money((clearance or {}).get("charges_open") or 0)
    opening_returns = money(
        (clearance or {}).get("return_charges_open") or 0)
    return {
        **kpi,
        "cod_opening": opening_cod,
        "cod_headline": money(kpi.get("cod_to_receive") or 0) + opening_cod,
        "cod_headline_count": int(kpi.get("cod_to_receive_count") or 0) +
            int((clearance or {}).get("delivered_not_cleared") or 0),
        "charges_opening": opening_charges,
        "charges_headline": money(kpi.get("charges_open") or 0) +
            opening_charges,
        "returns_opening_charges": opening_returns,
        "returns_headline_charges":
            money(kpi.get("returns_open_charges") or 0) + opening_returns,
        "returns_headline_count":
            int(kpi.get("returns_open_count") or 0) +
            int((clearance or {}).get("return_charges_open_count") or 0),
    }


def exception_cns(exceptions_text):
    """CNs named in a booking review's stored exception lines."""
    cns = []
    for line in str(exceptions_text or "").splitlines():
        if line.strip() and "|" in line:
            cns.append(line.split("|", 1)[0].strip())
    return cns


def exception_counts(exceptions_text, resolved_cns=None):
    """Real exceptions from a booking review: total and missing invoices.

    Stored lines are ``CN | status | reason | diff``. A parcel whose
    invoice was matched (``Full CN``/``Verify short CN``) but which had
    no shipment yet is not an exception and not a missing invoice --
    counting every "no shipment" line reported all 83 parcels of a
    cleared file as exceptions. Lines whose CN has since gained an EC
    Shipment (live or historical archive) are resolved and excluded.
    """
    resolved = set(resolved_cns or [])
    total = missing = 0
    for line in str(exceptions_text or "").splitlines():
        if not line.strip():
            continue
        cn = line.split("|", 1)[0].strip()
        if cn in resolved:
            continue
        diff = line.rsplit("|", 1)[-1].strip().casefold()
        if diff.startswith("unmatched"):
            total += 1
            missing += 1
        elif "no shipment" in diff and ("full cn" in diff or
                                        "verify short cn" in diff):
            continue  # invoice found; only the shipment link was pending
        else:
            total += 1
    return {"total": total, "missing_invoice": missing}


def setup_hints(cfg):
    """Plain-language setup gaps for a fresh or partial install."""
    hints = []
    if not cfg.get("company") or not cfg.get("customer"):
        hints.append("Complete EC Settings: choose the company and the "
                     "Shopify customer.")
    if not cfg.get("shopify_store_url"):
        hints.append("Shopify is not connected yet: add the store URL and "
                     "app credentials in EC Settings.")
    if not cfg.get("enable_cod_posting"):
        hints.append("COD posting is off: settlements can be drafted and "
                     "checked, but submitting will not post payments yet.")
    return hints


def _jsonable(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


_SHIPMENT_AGG = """
    SELECT ship.status AS status, ship.terms AS terms,
           ship.return_received AS return_received,
           CASE WHEN settled.shipment IS NULL THEN 0 ELSE 1 END AS settled,
           COUNT(*) AS count, SUM(ship.cod) AS cod, SUM(ship.fee) AS fee,
           SUM(COALESCE(cut.deducted, 0)) AS deducted,
           SUM(ship.booking_date >= %(week_ago)s) AS count_week,
           SUM(ship.booking_date >= %(month_ago)s) AS count_month
    FROM `tabEC Shipment` ship
    JOIN `tabSales Invoice` sale ON sale.name = ship.invoice
    LEFT JOIN (
        SELECT DISTINCT shipment FROM `tabEC COD Line`
        WHERE parenttype = 'EC Settlement' AND docstatus = 1
    ) settled ON settled.shipment = ship.name
    LEFT JOIN (
        SELECT shipment, SUM(amount) AS deducted FROM `tabEC Cutting Line`
        WHERE parenttype = 'EC Settlement' AND docstatus = 1
        GROUP BY shipment
    ) cut ON cut.shipment = ship.name
    WHERE sale.company = %(company)s AND sale.customer = %(customer)s
      AND COALESCE(ship.historical_review, '') = ''
      AND ship.terms != 'Historical'
    GROUP BY ship.status, ship.terms, ship.return_received, settled
"""


@frappe.whitelist(methods=["POST"])
def get_dashboard():
    """All dashboard figures in a handful of bounded aggregate queries."""
    frappe.has_permission("EC Shipment", ptype="read", throw=True)
    frappe.has_permission("EC Settlement", ptype="read", throw=True)
    cfg = frappe.get_single("EC Settings")
    hints = setup_hints({
        "company": cfg.company, "customer": cfg.customer,
        "shopify_store_url": cfg.get("shopify_store_url"),
        "enable_cod_posting": cfg.get("enable_cod_posting")})
    today = getdate(nowdate())
    result = {
        "today": str(today), "hints": hints,
        "kpi": headline_kpis(summarize_shipments([]), None),
        "settlements": summarize_settlements([]),
        "orders": {"imported_today": 0, "imported_week": 0,
                   "pending_dispatch": 0},
        "trend": trend([], [], today),
        "clearance": None, "exceptions": None,
        "recent_shipments": [], "recent_settlements": [],
    }
    if not cfg.company or not cfg.customer:
        return _jsonable(result)
    scope = {"company": cfg.company, "customer": cfg.customer,
             "week_ago": today - timedelta(days=7),
             "month_ago": today - timedelta(days=30),
             "month_start": today.replace(day=1),
             "trend_from": week_buckets(today)[0]}
    result["kpi"] = summarize_shipments(
        frappe.db.sql(_SHIPMENT_AGG, scope, as_dict=True))
    result["settlements"] = summarize_settlements(frappe.db.sql("""
        SELECT docstatus, COUNT(*) AS count,
               SUM(gross) AS gross, SUM(received) AS received,
               SUM(CASE WHEN posting_date >= %(month_start)s
                        THEN gross ELSE 0 END) AS gross_month,
               SUM(CASE WHEN posting_date >= %(month_start)s
                        THEN received ELSE 0 END) AS received_month,
               SUM(posting_date >= %(month_start)s) AS count_month
        FROM `tabEC Settlement`
        WHERE docstatus IN (0, 1)
        GROUP BY docstatus
    """, scope, as_dict=True))
    orders = frappe.db.sql("""
        SELECT
          SUM(DATE(so.creation) = %(today)s) AS imported_today,
          SUM(DATE(so.creation) >= %(week_ago)s) AS imported_week,
          SUM(ship.name IS NULL AND so.status NOT IN
              ('Completed', 'Closed', 'Cancelled')) AS pending_dispatch
        FROM `tabSales Order` so
        LEFT JOIN `tabEC Shipment` ship ON ship.sales_order = so.name
        WHERE so.company = %(company)s AND so.customer = %(customer)s
          AND so.docstatus = 1
          AND COALESCE(so.custom_ec_shopify_order_id, '') != ''
    """, {**scope, "today": today}, as_dict=True)
    if orders:
        result["orders"] = {key: int(orders[0].get(key) or 0)
                            for key in result["orders"]}
    shipment_days = frappe.db.sql("""
        SELECT ship.booking_date AS day, ship.status AS status,
               COUNT(*) AS count
        FROM `tabEC Shipment` ship
        JOIN `tabSales Invoice` sale ON sale.name = ship.invoice
        WHERE sale.company = %(company)s AND sale.customer = %(customer)s
          AND COALESCE(ship.historical_review, '') = ''
          AND ship.terms != 'Historical'
          AND ship.booking_date >= %(trend_from)s
        GROUP BY ship.booking_date, ship.status
    """, scope, as_dict=True)
    settlement_days = frappe.db.sql("""
        SELECT posting_date AS day, SUM(gross) AS gross
        FROM `tabEC Settlement`
        WHERE docstatus = 1 AND posting_date >= %(trend_from)s
        GROUP BY posting_date
    """, scope, as_dict=True)
    result["trend"] = trend(shipment_days, settlement_days, today)
    result["recent_shipments"] = frappe.db.sql("""
        SELECT ship.name AS name, ship.courier AS courier,
               ship.booking_date AS booking_date, ship.status AS status,
               ship.cod AS cod, ship.fee AS fee, ship.invoice AS invoice
        FROM `tabEC Shipment` ship
        JOIN `tabSales Invoice` sale ON sale.name = ship.invoice
        WHERE sale.company = %(company)s AND sale.customer = %(customer)s
          AND COALESCE(ship.historical_review, '') = ''
        ORDER BY ship.booking_date DESC, ship.creation DESC
        LIMIT 8
    """, scope, as_dict=True)
    for row in result["recent_shipments"]:
        row["booking_date"] = str(row["booking_date"] or "")
        row["status"] = map_status(row["status"]) or "Booked"
    result["recent_settlements"] = frappe.get_list(
        "EC Settlement", filters={"docstatus": ["in", [0, 1]]},
        fields=["name", "courier", "posting_date", "gross", "received",
                "docstatus"],
        order_by="posting_date desc, creation desc", limit_page_length=5)
    for row in result["recent_settlements"]:
        row["posting_date"] = str(row["posting_date"] or "")
    reviews = frappe.get_list(
        "EC Booking Review",
        fields=["name", "clearance_summary", "exceptions", "cutover_date"],
        order_by="modified desc", limit_page_length=1)
    if reviews:
        review = reviews[0]
        result["clearance"] = clearance_opening(review.get("clearance_summary"))
        if result["clearance"] is not None:
            result["clearance"]["review"] = review.name
        cns = exception_cns(review.get("exceptions"))
        resolved = []
        if cns:
            resolved = [row.name for row in frappe.get_list(
                "EC Shipment", filters={"name": ["in", cns[:5000]]},
                fields=["name"], limit_page_length=len(cns))]
        result["exceptions"] = {
            **exception_counts(review.get("exceptions"), resolved),
            "review": review.name}
    result["kpi"] = headline_kpis(result["kpi"], result["clearance"])
    return _jsonable(result)
