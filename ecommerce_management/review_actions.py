from datetime import timedelta

import frappe

from .legacy import as_day
from .reconciliation import candidates, scope, validate_link


def _load(review, write=False):
    if not isinstance(review, str) or not review:
        frappe.throw("Choose a saved review.")
    doc = frappe.get_doc("EC Booking Review", review, for_update=write)
    doc.check_permission("read")
    if write:
        doc.check_permission("write")
    cfg = frappe.get_single("EC Settings")
    rows = doc._rows(contacts=not write)
    if not cfg.company or not cfg.customer or any(
            str(r["shipper"]).strip().casefold() != cfg.company.strip().casefold() for r in rows.values()):
        frappe.throw("Check EC Settings and the statement shipper.")
    return doc, cfg, rows


@frappe.whitelist(methods=["POST"])
def overview(review, from_date=None, to_date=None):
    doc, cfg, rows = _load(review)
    days = [as_day(r["date"]) for r in rows.values()]
    start = as_day(from_date) if from_date else min(days) - timedelta(days=3)
    end = as_day(to_date) if to_date else max(days)
    if end < start:
        frappe.throw("Check the invoice date range.")
    fields = ["name", "company", "currency", "is_return", "posting_date", "grand_total",
              "outstanding_amount", "custom_ec_cn"]
    if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
        fields.append("custom_cn_number")
    visible = frappe.get_list("Sales Invoice", filters={"customer": cfg.customer, "docstatus": 1},
                              fields=fields, order_by="posting_date desc, name desc", limit_page_length=5001)
    if len(visible) > 5000:
        frappe.throw("More than 5000 customer invoices. Use historical comparison with a date range.")
    included, excluded = [], []
    for sale in visible:
        reason = scope(sale, cfg.company, start, end)
        if reason:
            excluded.append(dict(invoice=sale.name, date=str(sale.posting_date), reason=reason))
        else:
            included.append(sale)
    conditions = {"tracking": ["in", list(rows)]}
    if included:
        conditions["invoice"] = ["in", [s.name for s in included]]
    ships = frappe.get_list("EC Shipment", fields=["tracking", "invoice", "courier", "fee", "cod",
        "booking_date", "return_received", "sync_error", "status"], or_filters=conditions, limit_page_length=0)
    return dict(rows=candidates(included, rows, ships), start=str(start), end=str(end),
                included=len(included), excluded=excluded, customer=cfg.customer, company=cfg.company,
                modified=str(doc.modified))


@frappe.whitelist(methods=["POST"])
def link_invoice(review, invoice, cn, modified, booking_date, cod):
    frappe.only_for(["Accounts Manager", "System Manager"])
    if not all(isinstance(x, str) and x.strip() for x in (invoice, cn)):
        frappe.throw("Select an invoice and a full tracking number.")
    doc, cfg, rows = _load(review, write=True)
    row = rows.get(cn)
    if (str(doc.modified) != modified or not row or str(as_day(row["date"])) != booking_date
            or str(row["cod"]) != str(cod)):
        frappe.throw("Review changed. Refresh before linking.")
    frappe.get_doc("Company", cfg.company, for_update=True)
    sale = frappe.get_doc("Sales Invoice", invoice, for_update=True)
    sale.check_permission("read")
    sale.check_permission("write")
    try:
        validate_link(sale.as_dict(), cn, row, cfg.company, cfg.customer)
    except ValueError as error:
        frappe.throw(str(error))
    if (frappe.db.exists("EC Shipment", {"tracking": cn})
            or frappe.db.exists("EC Shipment", {"invoice": sale.name})):
        frappe.throw("An existing shipment already uses this invoice or CN.")
    refs = {"custom_ec_cn": ["in", [cn, cn[-5:]]]}
    if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
        refs["custom_cn_number"] = ["in", [cn, cn[-5:]]]
    if (sum(key.endswith(cn[-5:]) for key in rows) != 1 or frappe.get_all("Sales Invoice",
            filters={"docstatus": 1, "name": ["!=", sale.name], "company": cfg.company,
                     "customer": cfg.customer}, or_filters=refs, limit_page_length=1)):
        frappe.throw("Duplicate or ambiguous tracking reference. Review manually.")
    sale.custom_ec_cn = cn
    sale.save()
    sale.add_comment("Comment", "Tracking linked from EC Booking Review " + frappe.utils.escape_html(doc.name))
    return sale.name
