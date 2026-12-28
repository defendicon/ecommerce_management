import frappe
from .sync import refresh


@frappe.whitelist(methods=["POST"])
def check_status(invoice):
    doc = frappe.get_doc("Sales Invoice", invoice)
    doc.check_permission("read")
    if doc.company != frappe.get_single("EC Settings").company or doc.docstatus != 1 or doc.is_return:
        frappe.throw("Select a submitted sale for the configured company.")
    shipment = frappe.get_doc("EC Shipment", doc.custom_ec_cn)
    shipment.check_permission("write")
    if shipment.invoice != doc.name:
        frappe.throw("Invoice mismatch.")
    return refresh(shipment) or "Tracking unavailable. Previous status retained for review."


@frappe.whitelist(methods=["POST"])
def verify_delivery(shipment, evidence):
    """Manual review for courier CNs unavailable via the merchant API."""
    frappe.only_for(["Accounts Manager", "System Manager"])
    doc = frappe.get_doc("EC Shipment", shipment, for_update=True)
    doc.check_permission("write")
    sale = frappe.get_doc("Sales Invoice", doc.invoice)
    sale.check_permission("read")
    if (doc.return_received or sale.docstatus != 1 or not isinstance(evidence, str)
            or not evidence.strip() or len(evidence) > 160):
        frappe.throw("Enter a delivery evidence reference for an active shipment.")
    doc.add_comment("Comment", "Manual delivery verification: " + frappe.utils.escape_html(evidence))
    doc.db_set({"status": "Delivered", "checked_at": frappe.utils.now_datetime(), "sync_error": 0})


@frappe.whitelist()
def online_customer(company):
    frappe.has_permission("Sales Invoice", ptype="read", throw=True)
    cfg = frappe.get_single("EC Settings")
    if company == cfg.company and cfg.customer and frappe.has_permission("Customer", doc=cfg.customer):
        return cfg.customer


@frappe.whitelist(methods=["POST"])
def scan_preview(numbers, posting_date):
    from .matching import match
    from frappe.utils import getdate
    import re

    frappe.has_permission("EC Settlement", ptype="read", throw=True)
    if not isinstance(numbers, str) or not posting_date:
        frappe.throw("Enter tracking numbers and voucher date.")
    names = re.split(r"[\s,]+", numbers.strip())
    if len(names) > 200 or not all(re.fullmatch(r"[A-Za-z0-9-]{5,50}", x) for x in names):
        frappe.throw("Enter 1 to 200 valid CNs per batch.")
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Configure the online customer first.")
    ships = frappe.get_list("EC Shipment", filters={"name": ["in", names]},
                            fields=["name", "invoice", "booking_date", "status", "sync_error",
                                    "return_received", "cod"], limit_page_length=200)
    sales = frappe.get_list("Sales Invoice", filters={
        "name": ["in", [s.invoice for s in ships]], "company": cfg.company, "customer": cfg.customer,
        "currency": "PKR", "docstatus": 1, "is_return": 0
    }, fields=["name", "custom_ec_cn", "custom_ec_buyer", "posting_date", "outstanding_amount"],
        limit_page_length=200) if ships else []
    line = frappe.qb.DocType("EC COD Line")
    paid = {x[0] for x in frappe.qb.from_(line).select(line.shipment)
            .where((line.docstatus == 1) & (line.parenttype == "EC Settlement")
                   & line.shipment.isin(names)).run()}
    return match(names, {s.name: s for s in ships}, {s.name: s for s in sales}, paid, getdate(posting_date))
