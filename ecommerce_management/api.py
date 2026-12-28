import frappe
from .tracking import lookup


@frappe.whitelist(methods=["POST"])
def check_status(invoice):
    doc = frappe.get_doc("Sales Invoice", invoice)
    doc.check_permission("read")
    if doc.company != frappe.conf.get("postex_company") or doc.docstatus != 1 or doc.is_return:
        frappe.throw("Select a submitted sale for the configured PostEx company.")
    try:
        return lookup(doc.custom_ec_cn, frappe.conf.get("postex_token"),
                      frappe.conf.get("postex_tracking_path"))
    except (ValueError, OSError, AttributeError):
        frappe.throw("Unable to verify PostEx status. Check configuration and CN.")
