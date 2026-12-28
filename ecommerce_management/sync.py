import re
from http.client import HTTPException

import frappe
from frappe.utils import now_datetime

from .tracking import lookup


def validate_cn(doc, method=None):
    cn = (doc.get("custom_ec_cn") or "").strip()
    if cn and (doc.is_return or not re.fullmatch(r"[A-Za-z0-9-]{5,50}", cn)):
        frappe.throw("Use the original sale and a valid tracking number.")
    if not doc.is_new():
        shipment = frappe.db.get_value("EC Shipment", {"invoice": doc.name}, "tracking")
        if shipment:
            historical = frappe.db.get_value("EC Shipment", {"invoice": doc.name}, "historical_review")
            previous = doc.get_doc_before_save()
            if historical and previous:
                if any(previous.get(k) != doc.get(k) for k in
                       ("custom_cn_number", "custom_ec_cn", "custom_ec_fee", "custom_ec_terms")):
                    frappe.throw("Booking fields are locked by an archived shipment.")
                return
            if shipment != cn:
                frappe.throw("Tracking is locked by the shipment.")
            old = doc.get_doc_before_save()
            if old and any(old.get(k) != doc.get(k) for k in ("custom_ec_fee", "custom_ec_terms")):
                frappe.throw("Booking charges and terms are locked by the shipment.")
    if cn and frappe.db.exists("Sales Invoice", {"custom_ec_cn": cn, "docstatus": 1,
                                                   "name": ["!=", doc.name or ""]}):
        frappe.throw("Tracking already used on a submitted sale.")
    doc.custom_ec_cn = cn or None


def refresh(shipment):
    if shipment.courier != "PostEx":
        frappe.throw("Use manual verification for this courier.")
    if shipment.get("historical_review"):
        frappe.throw("Archived tracking is read-only.")
    try:
        status = lookup(shipment.name, frappe.conf.get("postex_token"),
                        frappe.conf.get("postex_tracking_path"))
        if len(status) > 140:
            raise ValueError()
    except (ValueError, AttributeError, OSError, HTTPException):
        shipment.db_set({"checked_at": now_datetime(), "sync_error": 1})
        return None
    shipment.db_set({"checked_at": now_datetime(), "status": status, "sync_error": 0})
    return status


def poll():
    settings = frappe.get_single("EC Settings")
    if not settings.enable_status_sync or not frappe.conf.get("postex_token"):
        return
    names = frappe.get_all("EC Shipment", filters={"courier": "PostEx", "return_received": 0, "terms": ["!=", "Historical"]},
                           order_by="checked_at asc, creation asc", limit_page_length=20, pluck="name")
    for name in names:
        shipment = frappe.get_doc("EC Shipment", name)
        if frappe.db.get_value("Sales Invoice", shipment.invoice, "company") == settings.company:
            refresh(shipment)
