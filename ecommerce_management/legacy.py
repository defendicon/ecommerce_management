"""Read-only review of older manual consignment numbers."""
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal




def as_day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError("Check the statement booking dates.")


def compare(sales, rows):
    by_suffix, by_pair = defaultdict(list), defaultdict(list)
    dates = {}
    for cn, row in rows.items():
        dates[cn] = as_day(row["date"])
        by_suffix[cn[-5:]].append(cn)
        by_pair[dates[cn], row["cod"]].append(cn)
    def reference(s):
        return str(s.get("custom_ec_cn") or s.get("custom_cn_number") or "").strip()

    references = Counter(reference(s)[-5:] for s in sales if reference(s))
    result, reserved = [], set()
    for sale in sales:
        key = reference(sale)
        manual = str(sale.get("custom_cn_number") or "").strip()
        day = as_day(sale["posting_date"])
        amount = Decimal(str(sale["grand_total"]))
        candidates = by_suffix.get(key, []) if len(key) == 5 and key.isdigit() else ([key] if key in rows else [])
        issues = []
        if not key:
            issues.append("Missing CN")
        if key and references[key[-5:]] > 1:
            issues.append("Repeated invoice CN")
        if manual and manual != key and not (len(manual) == 5 and key.endswith(manual)):
            issues.append("Invoice fields conflict")
        if key and len(candidates) != 1:
            issues.append("Ambiguous suffix" if candidates else "CN not found")
        cn = candidates[0] if len(candidates) == 1 else None
        if cn:
            if day != dates[cn]:
                issues.append("Date mismatch")
            if amount != rows[cn]["cod"]:
                issues.append("COD mismatch")
            if rows[cn]["status"] != "Delivered":
                issues.append("Check delivery")
            if day == dates[cn] and amount == rows[cn]["cod"]:
                reserved.add(cn)
        result.append(dict(invoice=sale["name"], date=str(day), total=str(amount),
                           reference=key, cn=cn, booked=str(dates[cn]) if cn else None,
                           cod=str(rows[cn]["cod"]) if cn else None,
                           status=rows[cn]["status"] if cn else None,
                           issue=", ".join(issues), suggestions=[]))
    for line in result:
        if line["issue"]:
            pair = (as_day(line["date"]), Decimal(line["total"]))
            line["suggestions"] = [cn for cn in by_pair[pair]
                                   if cn not in reserved and rows[cn]["status"] == "Delivered"][:5]
    return sorted(result, key=lambda r: not r["issue"])
