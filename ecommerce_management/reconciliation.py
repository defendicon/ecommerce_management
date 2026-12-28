"""Parcel-centred comparison. Suggestions never change archive or payment eligibility."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from .legacy import as_day
from .review import money


def scope(sale, company, start, end):
    if sale["company"] != company:
        return "Other company"
    if sale["is_return"]:
        return "Credit note"
    if sale["currency"] != "PKR":
        return "Other currency"
    if not start <= as_day(sale["posting_date"]) <= end:
        return "Outside dates"
    return ""


def exact_reference(sale, cn, row):
    old = str(sale.get("custom_cn_number") or "").strip()
    return (len(cn) > 5 and len(old) == 5 and old.isdigit() and cn.endswith(old)
            and not sale.get("custom_ec_cn") and as_day(sale["posting_date"]) == as_day(row["date"])
            and money(sale["grand_total"]) == row["cod"] and row["status"] == "Delivered"
            and Decimal(str(sale["outstanding_amount"])) in (0, row["cod"]))


def historical_difference(sale, cn, row):
    old = str(sale.get("custom_cn_number") or "").strip()
    total = Decimal(str(sale["grand_total"]))
    return (len(cn) > 5 and len(old) == 5 and old.isdigit() and cn.endswith(old)
            and row["status"] == "Delivered" and 0 <= (as_day(row["date"]) - as_day(sale["posting_date"])).days <= 3
            and total > 0 and row["cod"] > 0 and abs(total - row["cod"]) == 1
            and Decimal(str(sale["outstanding_amount"])) == 0)


def candidates(sales, rows, shipments):
    full, short, no_cn, suffix = (defaultdict(list) for _ in range(4))
    for cn in rows:
        suffix[cn[-5:]].append(cn)
    occupied = {s["invoice"]: s for s in shipments}
    booked = {s["tracking"]: s for s in shipments}
    for sale in sales:
        ref = str(sale.get("custom_ec_cn") or sale.get("custom_cn_number") or "").strip()
        if not ref and sale["name"] not in occupied:
            no_cn[as_day(sale["posting_date"]), Decimal(str(sale["grand_total"]))].append(sale)
        elif len(ref) == 5 and ref.isdigit():
            short[ref].append(sale)
        elif ref:
            full[ref].append(sale)

    result = []
    for cn, row in rows.items():
        day, amount = as_day(row["date"]), row["cod"]
        status = row["status"]
        returned = "return" in status.lower() or "origin" in status.lower()
        ship = booked.get(cn)
        refs = full[cn] + short[cn[-5:]]
        ambiguous = bool(short[cn[-5:]] and len(suffix[cn[-5:]]) > 1)
        possible = no_cn[day, amount] if not refs and not ship else []
        sale = refs[0] if len(refs) == 1 else None
        linked = bool(sale and sale.get("custom_ec_cn") == cn)
        exact = False
        linked_delay = False
        variance_link = False
        category = "Shipment or CN conflict"
        if len(refs) > 1 or ambiguous:
            category = "Duplicate CN"
            issue = "Duplicate or ambiguous CN"
        elif ship and (not sale or ship["courier"] != "PostEx" or ship["invoice"] != sale["name"]):
            issue = "Check existing shipment"
        elif not sale:
            category = "Missing invoice reference"
            issue = "Suggested by date and COD" if len(possible) == 1 else (
                "Multiple possible invoices" if possible else "No invoice found")
        else:
            legacy = str(sale.get("custom_cn_number") or "").strip()
            lag = (day - as_day(sale["posting_date"])).days
            delta = Decimal(str(sale["grand_total"])) - amount
            if sale["name"] in occupied and occupied[sale["name"]]["tracking"] != cn:
                issue = "Invoice already booked elsewhere"
            elif legacy and legacy != cn and not (len(legacy) == 5 and cn.endswith(legacy)):
                issue = "Invoice CN conflict"
            elif ship and (ship.get("sync_error") or ship.get("status") not in (None, "", status)
                           or ship["return_received"] or money(ship["cod"]) != amount
                           or money(ship["fee"]) != row["fee"] or as_day(ship["booking_date"]) != day):
                issue = "Check shipment or return"
            elif delta:
                category = "Amount difference"
                if not ship and historical_difference(sale, cn, row):
                    if linked:
                        category = "Linked variance"
                    elif not sale.get("custom_ec_cn"):
                        variance_link = True
                issue = f"Amount review · invoice minus COD {delta:+.2f}"
                if lag:
                    issue += f" · {lag:+d} days"
            elif 1 <= lag <= 3:
                category = "Date difference"
                linked_delay = linked and len(cn) > 5 and status == "Delivered"
                delay = f"Booked {lag} day{'s' if lag > 1 else ''} later"
                issue = delay if linked else "Suggested · " + delay
            elif lag:
                category = "Date difference"
                issue = "Date mismatch"
            elif status != "Delivered":
                issue = "Check delivery"
            else:
                exact = True
                issue = "Linked" if linked else ("Shipment on file" if ship else "Verify short CN")
        balance = Decimal(str(sale["outstanding_amount"])) if sale else None
        # A saved full CN can resolve a short delay without becoming an exact date match.
        reconciled = exact or linked_delay
        if reconciled and balance == 0:
            issue += " · " + ("Historical" if amount else "Zero COD")
        if reconciled and balance and balance != amount:
            category = "Partial or adjusted balance"
            issue += " · Check balance"
        needs_review = not returned and (not reconciled or balance not in (0, amount))
        if status != "Delivered" and not returned and category != "Duplicate CN":
            category = "Undelivered" if status.lower() == "undelivered" else "Check delivery"
        if linked and not exact:
            issue = "Linked · " + issue
        shipment = ship if ship and ship["courier"] == "PostEx" else None
        result.append(dict(cn=cn, date=str(day), buyer=row.get("buyer", ""), phone=row.get("phone", ""),
            cod=str(amount), fee=str(row["fee"]), status=status, reason=row.get("reason") or "",
            invoices=[s["name"] for s in (refs or possible)][:10],
            invoice_date=str(sale["posting_date"]) if sale else "",
            balance=str(balance) if sale else "", total=str(sale["grand_total"]) if sale else "",
            issue=issue, matched=exact, missing=status == "Delivered" and not refs and not ship, returned=returned,
            pending=bool(status == "Delivered" and sale and not ambiguous and balance > 0 and amount > 0
                         and (not ship or (ship["invoice"] == sale["name"] and ship["courier"] == "PostEx"
                                           and not ship["return_received"]))),
            needs_review=needs_review, review_category=category if needs_review else "",
            variance_link=variance_link, linked=linked, shipment=shipment["tracking"] if shipment else "",
            received_return=bool(shipment and shipment["return_received"]),
            bulk_ready=bool(exact and not ship and exact_reference(sale, cn, row)),
            can_link=bool(not ship and not linked and not ambiguous and len(refs) <= 1
                          and status == "Delivered" and (not refs or exact or issue.startswith("Suggested ·")))))
    return result


def validate_link(sale, cn, row, company, customer, *, variance=False):
    day = as_day(row["date"])
    if (sale["docstatus"] != 1 or sale["customer"] != customer
            or scope(sale, company, day - timedelta(days=3), day)
            or sale.get("custom_ec_cn") or row["status"] != "Delivered"
            or (not variance and money(sale["grand_total"]) != row["cod"])):
        raise ValueError("Check submitted sale, date, existing CN, delivery and exact COD.")
    if variance and not historical_difference(sale, cn, row):
        raise ValueError("Only verified PKR 1 differences on cleared historical sales qualify.")
    old = str(sale.get("custom_cn_number") or "").strip()
    if old and old != cn and not (len(old) == 5 and old.isdigit() and cn.endswith(old)):
        raise ValueError("The existing invoice reference conflicts with this parcel.")
