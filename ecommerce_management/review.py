"""Read-only review of courier statements. No stock or ledger writes."""
from decimal import Decimal
from openpyxl import load_workbook

HEADERS = ("BookingDate", "CNNo", "Name", "Contact", "Shipper Name", "Destination",
           "COD Amount", "Current Status", "Undelivered Reason", "Delivery Charges")


def money(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal(".01")):
        raise ValueError("Invalid PKR amount")
    return amount


def bookings(path, *, contacts=False):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = book.active.values
        header = tuple(str(x).strip() for x in next(rows))
        if any(header.count(key) != 1 for key in HEADERS):
            raise ValueError("Check PostEx booking headers")
        result = {}
        for number, row in enumerate(rows, 2):
            if all(x is None for x in row):
                continue
            data = dict(zip(header, row))
            cn = str(data["CNNo"] or "").strip()
            if not cn or cn in result:
                raise ValueError(f"Missing or duplicate CN on row {number}")
            result[cn] = dict(date=data["BookingDate"], shipper=data["Shipper Name"],
                              status=str(data["Current Status"]).strip(),
                              cod=money(data["COD Amount"]), fee=money(data["Delivery Charges"]),
                              reason=data["Undelivered Reason"])
            if contacts:
                result[cn].update(buyer=str(data["Name"] or "").strip(),
                                  phone=str(data["Contact"] or "").strip())
        return result
    finally:
        book.close()


def preview(report, selected, settled, open_credit, allocations, income_wh, sales_wh, received):
    """Caller supplies prior paid CNs and verified unpaid booking balances."""
    selected = list(selected)
    if not selected or len(set(selected)) != len(selected):
        raise ValueError("Choose distinct CNs")
    gross = Decimal(0)
    for cn in selected:
        row = report[cn]
        if cn in settled or row["status"] != "Delivered" or money(row["cod"]) <= 0:
            raise ValueError("Ineligible COD")
        gross += money(row["cod"])
    cutting = Decimal(0)
    for cn, value in allocations.items():
        amount = money(value)
        if amount > money(open_credit.get(cn, 0)):
            raise ValueError("Cutting exceeds unpaid booking balance")
        cutting += amount
    net = gross - money(income_wh) - money(sales_wh) - cutting
    if net < 0:
        raise ValueError("Deductions exceed voucher")
    return dict(gross=gross, cutting=cutting, expected=net, difference=money(received)-net)


if __name__ == "__main__":
    import sys
    data = bookings(sys.argv[1])
    for status in sorted({r["status"] for r in data.values()}):
        group = [r for r in data.values() if r["status"] == status]
        print(status, len(group), "positive COD", sum(r["cod"] > 0 for r in group),
              "COD", sum(r["cod"] for r in group), "charges", sum(r["fee"] for r in group))
