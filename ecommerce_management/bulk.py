"""Manual slips and exact matches from a saved booking statement."""
import re
from decimal import Decimal, ROUND_HALF_UP

from .legacy import as_day
from .review import money


def parse_slips(text, date, rows=None):
    if not isinstance(text, str) or not 1 <= len(text.strip().splitlines()) <= 100:
        raise ValueError("Paste 1 to 100 slips.")
    invoices, numbers, result = set(), set(), []
    for n, line in enumerate(text.strip().splitlines(), 1):
        parts = re.split(r"[\s,]+", line.strip())
        if len(parts) != (2 if rows is not None else 3):
            raise ValueError(f"Row {n}: use invoice and CN, plus fee only without a statement.")
        invoice, cn = parts[:2]
        if not re.fullmatch(r"[A-Za-z0-9-]{5,50}", cn):
            raise ValueError(f"Row {n}: check tracking number.")
        if invoice.lower() in invoices or cn.lower() in numbers:
            raise ValueError(f"Row {n}: repeated invoice or CN.")
        invoices.add(invoice.lower())
        numbers.add(cn.lower())
        if rows is not None:
            if cn not in rows:
                raise ValueError(f"Row {n}: full CN missing from statement.")
            row = rows[cn]
        else:
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", parts[2]):
                raise ValueError(f"Row {n}: enter a PKR fee without thousands separators.")
            row = dict(date=date, fee=money(parts[2]))
        result.append(dict(invoice=invoice, tracking=cn, fee=str(row["fee"]),
                           booking_date=str(as_day(row["date"]))))
    return result


def statement_issue(ship, row):
    if not ship:
        return "No matching shipment"
    if ship.historical_review or ship.return_received:
        return "Archive or physical return"
    if as_day(ship.booking_date) != as_day(row["date"]):
        return "Check booking date"
    if money(ship.cod) != row["cod"] or money(ship.fee) != row["fee"]:
        return "Check COD or charges"
    if row["status"] != "Delivered":
        return "Check courier status"
    if ship.status == "Delivered" and not ship.sync_error:
        return "Already verified"
    if ship.status and ship.status != "Delivered":
        return "Check previous status"
    return ""


def tax(gross, rate):
    percent = money(rate)
    if percent > 100:
        raise ValueError("Check the voucher rate.")
    return (money(gross) * percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def invoice_summary(sales, rows):
    from .legacy import compare

    result = {}
    for line in compare(sales, rows):
        if not line["cn"] or line["issue"] not in ("", "Check delivery"):
            continue
        label = "Full CN" if line["cn"] == line["reference"] else "Verify short CN"
        result[line["cn"]] = f"{label} · {line['invoice']}"
    return result
