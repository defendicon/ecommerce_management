import frappe
from frappe.utils import getdate, nowdate

from .booking import _invoice, book
from .bulk import parse_slips, statement_issue
from .review import money


def _statement(review, courier):
    if not isinstance(review, str) or not review or courier != "PostEx":
        frappe.throw("Select a saved PostEx booking review.")
    doc = frappe.get_doc("EC Booking Review", review)
    doc.check_permission("read")
    rows = doc._rows()
    company = frappe.get_single("EC Settings").company
    if not company or any(str(r["shipper"]).strip().casefold() != company.strip().casefold()
                          for r in rows.values()):
        frappe.throw("Check the statement shipper.")
    return rows


@frappe.whitelist(methods=["POST"])
def slips(text, courier, terms, booking_date=None, review=None, confirmed=None):
    frappe.has_permission("EC Shipment", ptype="create", throw=True)
    if terms not in ("Credit", "Paid at booking"):
        frappe.throw("Choose booking terms.")
    if not isinstance(courier, str) or not frappe.db.exists("EC Courier", {"name": courier, "enabled": 1}):
        frappe.throw("Choose an enabled courier.")
    rows = _statement(review, courier) if review else None
    try:
        batch = parse_slips(text, booking_date, rows)
    except ValueError as exc:
        frappe.throw(str(exc))
    for item in sorted(batch, key=lambda x: x["invoice"]):
        sale = _invoice(item["invoice"], lock=bool(confirmed))
        sale.check_permission("write")
        cn = item["tracking"]
        if (sale.name != item["invoice"] or (sale.custom_ec_cn and sale.custom_ec_cn != cn)
                or frappe.db.exists("EC Shipment", {"invoice": sale.name})
                or frappe.db.exists("EC Shipment", {"tracking": cn})):
            frappe.throw(f"Check invoice or existing shipment for {sale.name}.")
        legacy = str(sale.get("custom_cn_number") or "").strip()
        if legacy and legacy != cn and not (len(legacy) == 5 and cn.endswith(legacy)):
            frappe.throw(f"Check the original CN for {sale.name}.")
        day = getdate(item["booking_date"])
        if day < sale.posting_date or day > getdate(nowdate()):
            frappe.throw(f"Check booking date for {sale.name}.")
        cod = money(sale.outstanding_amount)
        total = money(sale.rounded_total or sale.grand_total)
        if cod != total or (rows is not None and rows[cn]["cod"] != cod):
            frappe.throw(f"Check COD or prior payments on {sale.name}. Use individual review.")
        item.update(cod=str(cod), courier=courier, terms=terms)
    if not confirmed:
        return batch
    if frappe.parse_json(confirmed) != batch:
        frappe.throw("Data changed. Preview the slips again.")
    return [book(**item) for item in batch]


@frappe.whitelist(methods=["POST"])
def deliveries(review, confirmed=None):
    from .api import verify_batch

    frappe.only_for(["Accounts Manager", "System Manager"])
    rows = _statement(review, "PostEx")
    ships = frappe.get_list("EC Shipment", filters={"courier": "PostEx", "name": ["in", list(rows)]},
        fields=["name", "invoice", "status", "cod", "fee", "booking_date", "historical_review",
                "return_received", "sync_error"], limit_page_length=0)
    by_cn = {s.name: s for s in ships}
    result = []
    for cn, row in rows.items():
        ship = by_cn.get(cn)
        result.append(dict(cn=cn, invoice=ship.invoice if ship else "", status=row["status"],
                           cod=str(row["cod"]), fee=str(row["fee"]), issue=statement_issue(ship, row)))
    if not confirmed:
        return result
    selected = frappe.parse_json(confirmed)
    if not isinstance(selected, list) or not selected or len(selected) > 50:
        frappe.throw("Choose 1 to 50 rows.")
    valid = [r for r in result if not r["issue"]]
    if any(r not in valid for r in selected):
        frappe.throw("Statement or shipment changed. Preview again.")
    return verify_batch([r["cn"] for r in selected], "Booking review " + review)
