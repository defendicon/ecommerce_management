"""Read-only COD voucher preview, independent of the accounting writer."""
from .review import money


def match(numbers, shipments, sales, paid, date):
    seen, rows = set(), []
    for cn in numbers:
        row = {"shipment": cn}
        rows.append(row)
        ship = shipments.get(cn)
        sale = sales.get(ship.invoice) if ship else None
        if cn in seen:
            row["issue"] = "Duplicate in batch"
        elif ship and getattr(ship, "historical_review", None):
            row["issue"] = "Archived delivery"
        elif not sale or sale.custom_ec_cn != cn:
            row["issue"] = "No accessible matching sale"
        elif cn in paid:
            row["issue"] = "Previously settled"
        elif ship.return_received or ship.status != "Delivered" or ship.sync_error:
            row["issue"] = "Check delivery or return"
        elif max(sale.posting_date, ship.booking_date) > date:
            row["issue"] = "Later than voucher"
        elif not ship.cod:
            row["issue"] = "Zero COD"
        elif sale.outstanding_amount <= 0 or money(sale.outstanding_amount) != money(ship.cod):
            row["issue"] = "Check invoice balance"
        else:
            row.update(invoice=sale.name, buyer=sale.custom_ec_buyer or "", amount=ship.cod)
        seen.add(cn)
    return rows
