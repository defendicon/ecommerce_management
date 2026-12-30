"""Dispatch a confirmed Sales Order: Delivery Note, invoice and EC Shipment.

One transaction. The invoice is submitted at dispatch unless EC Settings
invoice_on_dispatch is off, in which case a draft invoice is created so the
shipment and COD can still be tracked; submit it before settlement.
"""
import re
from datetime import date

import frappe
from frappe.utils import getdate, nowdate

from .booking import _amount, book
from .review import money


def _mappers():
    from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note
    from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

    return make_delivery_note, make_sales_invoice


def _order(name, *, lock=False):
    if not isinstance(name, str) or not name.strip():
        frappe.throw("Choose a Sales Order.")
    order = frappe.get_doc("Sales Order", name, for_update=lock)
    order.check_permission("read")
    cfg = frappe.get_single("EC Settings")
    if (not cfg.company or not cfg.customer or order.company != cfg.company
            or order.customer != cfg.customer or order.docstatus != 1
            or order.currency != "PKR"):
        frappe.throw("Select a submitted PKR Sales Order for the configured online customer.")
    return order, cfg


@frappe.whitelist(methods=["POST"])
def dispatch_state(sales_order):
    if not isinstance(sales_order, str) or not sales_order.strip():
        return None
    order = frappe.get_doc("Sales Order", sales_order)
    order.check_permission("read")
    cfg = frappe.get_single("EC Settings")
    if (not cfg.company or not cfg.customer or order.company != cfg.company
            or order.customer != cfg.customer or order.docstatus != 1
            or order.currency != "PKR"):
        return None
    shipment = frappe.db.get_value("EC Shipment", {"sales_order": order.name},
                                   ["name", "delivery_note", "invoice"], as_dict=True)
    return dict(
        default_courier=cfg.default_courier,
        cod=float(money(order.grand_total)),
        buyer=order.get("custom_ec_buyer") or "",
        shopify_order=order.get("custom_ec_shopify_order_name") or "",
        shipment=shipment.name if shipment else None,
        delivery_note=shipment.delivery_note if shipment else None,
        invoice=shipment.invoice if shipment else None,
        can_dispatch=bool(not shipment and order.has_permission("write")
                          and frappe.has_permission("EC Shipment", ptype="create")),
    )


@frappe.whitelist(methods=["POST"])
def dispatch(sales_order, courier, tracking, booking_date, fee, cod=None, terms="Credit"):
    order, cfg = _order(sales_order, lock=True)
    order.check_permission("write")
    for doctype in ("Delivery Note", "Sales Invoice", "EC Shipment"):
        frappe.has_permission(doctype, ptype="create", throw=True)
    if not isinstance(courier, str) or not courier or not frappe.db.exists(
            "EC Courier", {"name": courier, "enabled": 1}):
        frappe.throw("Choose an enabled courier.")
    if terms not in ("Credit", "Paid at booking"):
        frappe.throw("Choose booking terms.")
    if not isinstance(tracking, str) or not re.fullmatch(r"[A-Za-z0-9-]{5,50}", tracking.strip()):
        frappe.throw("Enter a valid courier tracking number.")
    cn = tracking.strip()
    try:
        day = date.fromisoformat(str(booking_date))
    except (TypeError, ValueError):
        frappe.throw("Enter the dispatch date.")
    if day > getdate(nowdate()):
        frappe.throw("Dispatch date cannot be in the future.")
    charge = _amount(fee)
    amount = _amount(order.grand_total if cod is None else cod)
    if amount and money(amount) != money(order.grand_total):
        frappe.throw("COD must match the Sales Order total. Use zero only for a non-COD parcel.")
    if frappe.db.get_value("EC Shipment", {"sales_order": order.name}, "name", for_update=True):
        frappe.throw("This Sales Order is already dispatched.")
    if frappe.db.get_value("EC Shipment", {"tracking": cn}, "name", for_update=True):
        frappe.throw("This tracking number already has a shipment.")
    if order.get("custom_ec_cn") and order.custom_ec_cn != cn:
        frappe.throw("The Sales Order has a different tracking number.")

    make_delivery_note, make_sales_invoice = _mappers()
    note = make_delivery_note(order.name)
    note.update(dict(posting_date=day, set_posting_time=1))
    if cfg.get("dispatch_warehouse"):
        for row in note.items:
            row.warehouse = cfg.dispatch_warehouse
    note.insert()
    note.submit()

    invoice = make_sales_invoice(note.name)
    invoice.update(dict(
        posting_date=day, set_posting_time=1, due_date=day, update_stock=0,
        custom_ec_order=order.get("custom_ec_shopify_order_name")
        or order.get("custom_ec_shopify_order_id"),
        custom_ec_buyer=order.get("custom_ec_buyer"),
        custom_ec_phone=order.get("custom_ec_phone"),
        custom_ec_address=order.get("custom_ec_address"),
        custom_ec_cn=cn, custom_ec_fee=charge, custom_ec_terms=terms,
    ))
    invoice.insert()
    submit_invoice = cfg.get("invoice_on_dispatch")
    submit_invoice = True if submit_invoice is None else bool(submit_invoice)
    if submit_invoice:
        invoice.submit()
        shipment = book(invoice=invoice.name, tracking=cn, booking_date=str(day),
                        fee=charge, cod=amount, courier=courier, terms=terms,
                        sales_order=order.name, delivery_note=note.name)
    else:
        ship = frappe.new_doc("EC Shipment")
        ship.update(dict(courier=courier, invoice=invoice.name, tracking=cn,
                         booking_date=day, terms=terms, fee=charge, cod=amount,
                         sales_order=order.name, delivery_note=note.name))
        ship.insert()
        shipment = ship.name
    order.db_set("custom_ec_cn", cn)
    return dict(sales_order=order.name, delivery_note=note.name, invoice=invoice.name,
                invoice_submitted=submit_invoice, shipment=shipment)


# --- Cancellation cascade -------------------------------------------------
# EC Shipment is not submittable, so cancelling a dispatched Sales Order /
# Delivery Note / Sales Invoice used to leave the shipment behind, and its
# Link fields then blocked deleting the cancelled documents. The hooks in
# hooks.py call cancel_linked_shipments on before_cancel / on_cancel /
# on_trash of those three DocTypes: an unsettled shipment is deleted with
# the document, a settled/final one blocks with a clear message instead.

#: Courier statuses after which the parcel outcome is final (mirrors
#: statement.FINAL) plus explicit settlement wording, compared lowercase.
FINAL_SHIPMENT_STATUSES = {
    "delivered", "return submitted", "settled", "collected",
    "cod collected", "payment received", "paid",
}

_LINK_FIELDS = {"Sales Order": "sales_order", "Delivery Note": "delivery_note",
                "Sales Invoice": "invoice"}


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def shipment_block_reason(shipment):
    """Why this shipment must not be deleted, or None when it is safe."""
    name = _get(shipment, "name")
    if _get(shipment, "historical_review"):
        return "it is an archived historical shipment"
    if _get(shipment, "return_received"):
        return "the physical return has already been received"
    if _get(shipment, "booking_journal"):
        return "its booking charges reference a Journal Entry"
    status = (_get(shipment, "status") or "").strip().lower()
    if status in FINAL_SHIPMENT_STATUSES:
        return f"its courier status is final ({_get(shipment, 'status')})"
    for line in ("EC COD Line", "EC Cutting Line"):
        if frappe.db.exists(line, {"shipment": name,
                                   "parenttype": "EC Settlement"}):
            return "it is referenced by an EC Settlement"
    return None


def assert_shipment_deletable(shipment):
    reason = shipment_block_reason(shipment)
    if reason:
        frappe.throw(
            f"EC Shipment {_get(shipment, 'name')} cannot be deleted because "
            f"{reason}. Reverse or cancel the EC Settlement first, then "
            "cancel the invoice, delivery note and sales order.")


def _clear_cn(shipment):
    """Clear the CN (and invoice booking fields) the shipment wrote.

    Direct db writes only, so no validate hooks run on documents that are
    being cancelled; fields are cleared only when they still hold this
    shipment's tracking number.
    """
    tracking = _get(shipment, "tracking")
    targets = (("Sales Order", _get(shipment, "sales_order"),
                {"custom_ec_cn": None}),
               ("Sales Invoice", _get(shipment, "invoice"),
                {"custom_ec_cn": None, "custom_ec_fee": None,
                 "custom_ec_terms": None}))
    for doctype, name, values in targets:
        if not name or not frappe.db.exists(doctype, name):
            continue
        if frappe.db.get_value(doctype, name, "custom_ec_cn") == tracking:
            frappe.db.set_value(doctype, name, values, update_modified=False)


def delete_linked_shipment(shipment, *, ignore_permissions=False):
    assert_shipment_deletable(shipment)
    _clear_cn(shipment)
    frappe.delete_doc("EC Shipment", _get(shipment, "name"),
                      ignore_permissions=ignore_permissions)


def cancel_linked_shipments(doc, method=None):
    """doc_events hook: remove unsettled shipments linked to this document.

    Runs on before_cancel/on_cancel/on_trash of Sales Order, Delivery Note
    and Sales Invoice. Idempotent: later events find nothing left. All
    linked shipments are checked before any is deleted, so a settled
    shipment blocks the cancellation with its name and reason instead of
    leaving half-cleaned links. Deletion ignores EC Shipment delete
    permission because cancelling the parent document is the authorized
    action; the safety check above is the guard.
    """
    field = _LINK_FIELDS.get(doc.doctype)
    if not field or not doc.name:
        return
    shipments = frappe.get_all(
        "EC Shipment", filters={field: doc.name},
        fields=["name", "tracking", "status", "return_received",
                "historical_review", "booking_journal",
                "sales_order", "delivery_note", "invoice"],
        limit_page_length=0)
    for shipment in shipments:
        assert_shipment_deletable(shipment)
    for shipment in shipments:
        delete_linked_shipment(shipment, ignore_permissions=True)
        # Keep the in-memory document consistent when it is the invoice or
        # order whose CN was just cleared in the database.
        if doc.doctype in ("Sales Order", "Sales Invoice") and \
                doc.get("custom_ec_cn") == _get(shipment, "tracking"):
            doc.custom_ec_cn = None


@frappe.whitelist(methods=["POST"])
def cancel_shipment(shipment):
    """Manual cleanup from the EC Shipment form (delete permission required)."""
    if not isinstance(shipment, str) or not shipment.strip():
        frappe.throw("Choose an EC Shipment.")
    doc = frappe.get_doc("EC Shipment", shipment.strip())
    doc.check_permission("delete")
    result = dict(deleted=doc.name, sales_order=doc.get("sales_order"),
                  delivery_note=doc.get("delivery_note"), invoice=doc.get("invoice"))
    delete_linked_shipment(doc)
    return result
