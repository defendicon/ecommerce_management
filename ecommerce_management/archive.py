"""Create historical delivery records from reviewed, exact matches only."""
from .legacy import compare, as_day

# Object identity cannot be supplied by a JSON client.
IMPORT_CONTEXT = object()


def plan(matches, rows, selected):
    if not isinstance(selected, list) or not 1 <= len(selected) <= 100:
        raise ValueError("Select between 1 and 100 matching rows.")
    current = {r["invoice"]: r for r in matches}
    seen = set()
    result = []
    for choice in selected:
        if not isinstance(choice, dict) or not isinstance(choice.get("invoice"), str):
            raise ValueError("Invalid selection.")
        name = choice["invoice"]
        line = current.get(name)
        if not line or line.get("open_balance") or line["issue"] or not line["cn"] or name in seen:
            raise ValueError("Selection is no longer eligible. Refresh the comparison.")
        cn = line["cn"]
        source = rows[cn]
        if any(choice.get(k) != line[k] for k in ("cn", "date", "cod")) or choice.get("fee") != str(source["fee"]):
            raise ValueError("Statement changed. Refresh the comparison.")
        if source["status"] != "Delivered":
            raise ValueError("Only delivered records can be archived.")
        seen.add(name)
        result.append(dict(invoice=name, tracking=cn, booking_date=as_day(source["date"]),
                           cod=float(source["cod"]), fee=float(source["fee"]), terms="Historical"))
    return sorted(result, key=lambda x: x["invoice"])


def recheck(sale, cfg, row, rows):
    if (sale.outstanding_amount or sale.docstatus != 1 or sale.is_return or sale.currency != "PKR" or sale.company != cfg.company
            or sale.customer != cfg.customer or sale.name != row["invoice"]):
        raise ValueError("Sale changed or no longer eligible.")
    fresh = compare([sale.as_dict()], rows)[0]
    if fresh["issue"] or fresh["cn"] != row["tracking"]:
        raise ValueError("Invoice changed. Refresh the comparison.")
