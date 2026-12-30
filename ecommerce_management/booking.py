"""Book a courier slip against one submitted invoice in the current request transaction."""
import re
from datetime import date
from decimal import InvalidOperation

import frappe
from frappe.utils import getdate, nowdate

from .review import money


def _invoice(name, *, lock=False):
    if not isinstance(name, str) or not name.strip():
        frappe.throw("Choose a submitted invoice.")
    sale = frappe.get_doc("Sales Invoice", name, for_update=lock)
    sale.check_permission("read")
    cfg = frappe.get_single("EC Settings")
    if (not cfg.company or not cfg.customer or sale.company != cfg.company
            or sale.customer != cfg.customer or sale.is_return or sale.docstatus != 1
            or sale.currency != "PKR"):
        frappe.throw("Select a submitted PKR sale for the configured online customer.")
    return sale


def _payment(ship, outstanding, settled):
    if not ship.cod:
        return "Zero COD"
    if settled:
        return "Settled" if not outstanding else "Check settlement"
    if ship.return_received:
        return "Return under review" if outstanding else "Invoice cleared"
    if not outstanding:
        return "Invoice cleared"
    if outstanding < 0 or money(outstanding) != money(ship.cod):
        return "Check balance"
    if ship.sync_error:
        return "Check tracking"
    return "Awaiting COD" if ship.status == "Delivered" else "Unpaid"


@frappe.whitelist()
def overview(invoice):
    sale = _invoice(invoice)
    frappe.has_permission("EC Shipment", ptype="read", throw=True)
    name = frappe.db.get_value("EC Shipment", {"invoice": sale.name}, "name")
    if not name:
        return dict(default_courier=frappe.get_single("EC Settings").default_courier,
                    can_book=bool(sale.has_permission("write") and
                                  frappe.has_permission("EC Shipment", ptype="create")))
    ship = frappe.get_doc("EC Shipment", name)
    ship.check_permission("read")
    if ship.get("historical_review"):
        return dict(name=name, courier=ship.courier, delivery="Delivered (historical)", payment="Check original records", can_track=False)
    settled = bool(frappe.db.exists("EC COD Line", {
        "shipment": name, "docstatus": 1, "parenttype": "EC Settlement"}))
    delivery = ("Return received" if ship.return_received else
                "Check tracking" if ship.sync_error else ship.status or "Booked")
    return dict(name=name, courier=ship.courier, delivery=delivery,
                payment=_payment(ship, sale.outstanding_amount, settled),
                can_track=bool(ship.courier == "PostEx" and ship.has_permission("write") and frappe.conf.get("postex_token")
                               and frappe.conf.get("postex_tracking_path")))


def _amount(value):
    try:
        amount = money(value)
        if amount > 999999999999:
            raise ValueError()
        return float(amount)
    except (ValueError, InvalidOperation, TypeError):
        frappe.throw("Enter non-negative PKR amounts with up to two decimal places.")


@frappe.whitelist(methods=["POST"])
def book(invoice, tracking, booking_date, fee, cod, courier, terms="Credit", booking_journal=None,
         sales_order=None, delivery_note=None):
    if not isinstance(courier, str) or not courier or not frappe.db.exists("EC Courier", {"name": courier, "enabled": 1}):
        frappe.throw("Choose an enabled courier.")
    sale = _invoice(invoice, lock=True)
    sale.check_permission("write")
    frappe.has_permission("EC Shipment", ptype="create", throw=True)
    if not isinstance(tracking, str) or not re.fullmatch(r"[A-Za-z0-9-]{5,50}", tracking.strip()):
        frappe.throw("Enter a valid courier tracking number.")
    cn = tracking.strip()
    if terms == "Already Accounted":
        if not isinstance(booking_journal, str) or not booking_journal.strip():
            frappe.throw("Select the original booking Journal Entry.")
    elif booking_journal or terms not in ("Credit", "Paid at booking"):
        frappe.throw("Select booking terms.")
    if not isinstance(booking_date, str) or not booking_date:
        frappe.throw("Enter the date on the courier slip.")
    try:
        day = date.fromisoformat(booking_date)
    except ValueError:
        frappe.throw("Invalid booking date.")
    if day > getdate(nowdate()):
        frappe.throw("Booking date cannot be in the future.")
    charge, amount = _amount(fee), _amount(cod)
    if amount and (sale.outstanding_amount <= 0 or money(amount) != money(sale.outstanding_amount)):
        frappe.throw("COD must match the outstanding amount. Use zero only for a non-COD parcel.")
    # Row lock serializes two bookings of one invoice. Unique invoice and CN indexes
    # also reject simultaneous requests across different invoices.
    for field, value in (("invoice", sale.name), ("tracking", cn)):
        if frappe.db.get_value("EC Shipment", {field: value}, "name", for_update=True):
            frappe.throw("This invoice or tracking number already has a shipment. Reload to review.")
    if sale.custom_ec_cn and sale.custom_ec_cn != cn:
        frappe.throw("The invoice has a different tracking number. Check the original slip.")
    sale.custom_ec_cn = cn
    sale.custom_ec_terms = terms
    sale.custom_ec_fee = charge
    sale.save()
    ship = frappe.new_doc("EC Shipment")
    ship.update(dict(booking_journal=booking_journal or None, courier=courier, invoice=sale.name, tracking=cn, booking_date=day, terms=terms, fee=charge, cod=amount, sales_order=sales_order, delivery_note=delivery_note))
    ship.insert()
    return ship.name
