import frappe
from ecommerce_management.review import money


def execute(filters=None):
    columns = [
        dict(label=label, fieldname=key, fieldtype=kind, options=link, width=width)
        for label, key, kind, link, width in [
            ("Courier", "courier", "Link", "EC Courier", 130),
            ("CN", "name", "Link", "EC Shipment", 170),
            ("Invoice", "invoice", "Link", "Sales Invoice", 180),
            ("Booked", "booking_date", "Date", None, 115),
            ("Delivery", "status", "Data", None, 160),
            ("Review", "review", "Data", None, 165),
            ("COD (PKR)", "cod", "Currency", None, 120),
            ("Outstanding (PKR)", "balance", "Currency", None, 160),
            ("Open fees (PKR)", "open_fee", "Currency", None, 140),
        ]
    ]
    courier = (filters or {}).get("courier")
    data = frappe.get_list("EC Shipment", filters={"courier": courier} if courier else {},
                           fields=["name", "courier", "invoice", "booking_date", "status",
                           "terms", "fee", "cod", "return_received", "sync_error"],
                           order_by="booking_date desc", limit_page_length=0)
    if not data:
        return columns, []
    invoices = frappe.get_list("Sales Invoice", fields=["name", "outstanding_amount"],
                               filters={"name": ["in", [x.invoice for x in data]], "docstatus": 1},
                               limit_page_length=0)
    balances = {x.name: x.outstanding_amount for x in invoices}
    line = frappe.qb.DocType("EC Cutting Line")
    from frappe.query_builder.functions import Sum
    cuts = dict(frappe.qb.from_(line).select(line.shipment, Sum(line.amount))
                .where((line.docstatus == 1) & (line.parenttype == "EC Settlement")
                       & line.shipment.isin([x.name for x in data])).groupby(line.shipment).run())
    result = []
    for x in data:
        if x.invoice not in balances:
            continue
        x.balance = balances[x.invoice]
        x.open_fee = float(money(x.fee) - money(cuts.get(x.name, 0))) if x.terms == "Credit" else 0
        if x.terms == "Historical":
            x.review = "Historical only"
        elif x.return_received:
            x.review = "Return inspected"
        elif x.sync_error:
            x.review = "Check tracking"
        elif not x.cod:
            x.review = "Zero COD"
        elif not x.balance:
            x.review = "Invoice cleared"
        elif x.status == "Delivered":
            x.review = "Awaiting COD" if x.balance == x.cod else "Check amount"
        else:
            x.review = "Check delivery"
        result.append(x)
    summary = [
        dict(label=label, value=round(sum(x.get(key) for x in result if test(x)), 2),
             datatype="Currency", currency="PKR", indicator="Blue")
        for label, key, test in [
            ("Delivered awaiting COD", "balance", lambda x: x.review == "Awaiting COD"),
            ("Unallocated credit fees", "open_fee", lambda x: True),
        ]
    ]
    return columns, result, None, None, summary
