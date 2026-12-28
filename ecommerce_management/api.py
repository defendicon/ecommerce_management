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
    return verify_batch([shipment], evidence)


@frappe.whitelist(methods=["POST"])
def verify_batch(shipments, evidence):
    from .operations import delivery_allowed, validate_batch

    frappe.only_for(["Accounts Manager", "System Manager"])
    names = frappe.parse_json(shipments) if isinstance(shipments, str) else shipments
    try:
        validate_batch(names, evidence)
    except ValueError as error:
        frappe.throw(str(error))
    cfg = frappe.get_single("EC Settings")
    checked = []
    for name in sorted(names):
        doc = frappe.get_doc("EC Shipment", name, for_update=True)
        doc.check_permission("write")
        sale = frappe.get_doc("Sales Invoice", doc.invoice, for_update=True)
        sale.check_permission("read")
        if getattr(doc, "historical_review", None) or not delivery_allowed(doc, sale, cfg):
            frappe.throw(f"Check shipment {name}. Batch not applied.")
        if checked and doc.courier != checked[0].courier:
            frappe.throw("Verify one courier at a time.")
        checked.append(doc)
    for doc in checked:
        doc.add_comment("Comment", "Manual delivery verification: " + frappe.utils.escape_html(evidence.strip()))
        doc.db_set({"status": "Delivered", "checked_at": frappe.utils.now_datetime(), "sync_error": 0})
    return len(checked)


@frappe.whitelist(methods=["POST"])
def buyer_history(phone):
    from .operations import phone_variants

    frappe.has_permission("Sales Invoice", ptype="read", throw=True)
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Configure EC Settings first.")
    try:
        variants = phone_variants(phone)
    except ValueError as error:
        frappe.throw(str(error))
    sales = frappe.get_list("Sales Invoice", filters={
        "company": cfg.company, "customer": cfg.customer, "is_return": 0, "docstatus": 1,
        "custom_ec_phone": ["in", variants], "currency": "PKR"
    }, fields=["name", "posting_date", "custom_ec_order", "custom_ec_cn",
               "grand_total", "outstanding_amount"], order_by="posting_date desc, creation desc",
        limit_page_length=50)
    if sales and frappe.has_permission("EC Shipment", ptype="read"):
        ships = frappe.get_list("EC Shipment", filters={"invoice": ["in", [r.name for r in sales]]},
                                fields=["invoice", "status", "return_received", "sync_error"],
                                limit_page_length=50)
        statuses = {s.invoice: ("Return received" if s.return_received else
                    "Check tracking" if s.sync_error else s.status) for s in ships}
        for row in sales:
            row["delivery"] = statuses.get(row.name)
    return sales


@frappe.whitelist()
def online_customer(company):
    frappe.has_permission("Sales Invoice", ptype="read", throw=True)
    cfg = frappe.get_single("EC Settings")
    if company == cfg.company and cfg.customer and frappe.has_permission("Customer", doc=cfg.customer):
        return cfg.customer


@frappe.whitelist(methods=["POST"])
def scan_preview(numbers, posting_date, courier):
    if not isinstance(courier, str) or not courier:
        frappe.throw("Choose a courier.")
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
    ships = frappe.get_list("EC Shipment", filters={"courier": courier, "name": ["in", names]},
                            fields=["name", "invoice", "booking_date", "status", "sync_error",
                                    "return_received", "cod", "historical_review"], limit_page_length=200)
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
