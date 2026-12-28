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
