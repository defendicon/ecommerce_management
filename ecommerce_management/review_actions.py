from datetime import timedelta

import frappe

from .legacy import as_day
from .review import money
from .reconciliation import candidates, exact_reference, scope, validate_link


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
    return _link_batch(review, modified, [dict(invoice=invoice, cn=cn, booking_date=booking_date,
                                               cod=cod)], bulk=False)[0]


@frappe.whitelist(methods=["POST"])
def bulk_link(review, modified, selected):
    frappe.only_for(["Accounts Manager", "System Manager"])
    return _link_batch(review, modified, frappe.parse_json(selected), bulk=True)


@frappe.whitelist(methods=["POST"])
def link_difference(review, invoice, cn, modified, booking_date, cod, total, evidence):
    frappe.only_for(["Accounts Manager", "System Manager"])
    if not isinstance(evidence, str) or not 1 <= len(evidence.strip()) <= 140:
        frappe.throw("Provide a slip or order reference.")
    return _link_batch(review, modified, [dict(invoice=invoice, cn=cn, booking_date=booking_date,
                        cod=cod, total=total)], bulk=False, evidence=evidence.strip())[0]


def _link_batch(review, modified, items, *, bulk, evidence=None):
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        frappe.throw("Choose 1 to 50 verified invoice links.")
    for field in ("invoice", "cn"):
        if not all(isinstance(item, dict) and isinstance(item.get(field), str)
                   and item[field].strip() for item in items):
            frappe.throw("Select invoices and full tracking numbers.")
        if len({item[field].strip().casefold() for item in items}) != len(items):
            frappe.throw("Duplicate invoice or tracking number.")
    doc, cfg, rows = _load(review, write=True)
    if str(doc.modified) != modified:
        frappe.throw("Review changed. Refresh before linking.")
    frappe.get_doc("Company", cfg.company, for_update=True)
    prepared = []
    for item in sorted(items, key=lambda x: x["invoice"]):
        invoice, cn = item["invoice"], item["cn"]
        row = rows.get(cn)
        if (not row or str(as_day(row["date"])) != item.get("booking_date")
                or str(row["cod"]) != str(item.get("cod"))):
            frappe.throw("Statement changed. Refresh before linking.")
        sale = frappe.get_doc("Sales Invoice", invoice, for_update=True)
        sale.check_permission("read")
        sale.check_permission("write")
        snapshot = sale.as_dict()
        try:
            validate_link(snapshot, cn, row, cfg.company, cfg.customer, variance=evidence is not None)
            if evidence and (sale.name != invoice or money(snapshot["grand_total"]) != money(item["total"])):
                raise ValueError("Invoice changed. Reload the review.")
            if bulk and (sale.name != invoice or not exact_reference(snapshot, cn, row)):
                raise ValueError("Only unchanged, exact short-CN matches qualify for bulk linking.")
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
        prepared.append((sale, cn))

    # All writes stay in the same Frappe POST transaction.
    for sale, cn in prepared:
        sale.custom_ec_cn = cn
        sale.save()
        note = "Tracking linked from EC Booking Review " + frappe.utils.escape_html(doc.name)
        if evidence:
            note += frappe.utils.escape_html(
                f" · CN {cn} · Invoice PKR {sale.grand_total} · COD PKR {rows[cn]['cod']}"
                f" · No amount adjusted · Reference {evidence}")
        sale.add_comment("Comment", note)
    return [sale.name for sale, cn in prepared]
