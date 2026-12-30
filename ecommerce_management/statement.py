"""Apply a PostEx booking file to shipments and draft the weekly payout.

Status sync never overwrites a settled or physically returned shipment and
never moves a final status backwards. Fee corrections from the file are
applied only before any cutting has been allocated against the parcel.
"""
import frappe
from frappe.utils import now_datetime, nowdate

from .bulk_actions import _statement
from .review import money
from .settlement import history

_CANONICAL = {
    "delivered": "Delivered",
    "return submitted": "Return Submitted",
    "moved to origin branch": "Moved to Origin Branch",
    "undelivered": "UnDelivered",
    "in transit": "In Transit",
    "out for delivery": "Out for Delivery",
    "booked": "Booked",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
}
FINAL = {"Delivered", "Return Submitted"}


def map_status(raw):
    text = " ".join(str(raw or "").split())
    return _CANONICAL.get(text.casefold(), text[:140])


def plan_status_sync(rows, shipments, settled, deducted):
    """Return (updates, exceptions); pure, so the rules are unit-testable."""
    updates, exceptions = [], []
    for cn, row in rows.items():
        ship = shipments.get(cn)
        status = map_status(row["status"])
        if not ship:
            exceptions.append(dict(cn=cn, status=status, issue="No matching shipment"))
            continue
        if getattr(ship, "historical_review", None):
            exceptions.append(dict(cn=cn, status=status, issue="Historical shipment"))
            continue
        if money(ship.cod) != row["cod"]:
            exceptions.append(dict(cn=cn, status=status, issue="COD mismatch"))
            continue
        if cn in settled and status != "Delivered":
            exceptions.append(dict(cn=cn, status=status,
                                   issue="Already settled; status not overwritten"))
            continue
        if ship.return_received and status != "Return Submitted":
            exceptions.append(dict(cn=cn, status=status,
                                   issue="Physical return recorded; status not overwritten"))
            continue
        current = map_status(ship.status)
        if current in FINAL and status != current:
            exceptions.append(dict(cn=cn, status=status,
                                   issue=f"Final status {current} not overwritten"))
            continue
        fee = money(ship.fee)
        if row["fee"] != fee and (deducted.get(cn) or ship.terms == "Already Accounted"):
            exceptions.append(dict(cn=cn, status=status,
                                   issue="Charges differ after cutting; fee not changed"))
            continue
        if status == current and row["fee"] == fee and not ship.sync_error:
            continue
        updates.append(dict(cn=cn, invoice=ship.invoice, status=status,
                            fee=str(row["fee"]) if row["fee"] != fee else None))
    return updates, exceptions


def _shipments(rows):
    ships = frappe.get_list("EC Shipment", filters={"courier": "PostEx", "name": ["in", list(rows)]},
                            fields=["name", "invoice", "status", "cod", "fee", "terms",
                                    "booking_date", "historical_review", "return_received",
                                    "sync_error"],
                            limit_page_length=0)
    return {ship.name: ship for ship in ships}


def _apply(updates):
    for update in updates:
        ship = frappe.get_doc("EC Shipment", update["cn"], for_update=True)
        ship.check_permission("write")
        values = dict(status=update["status"], checked_at=now_datetime(), sync_error=0)
        if update["fee"] is not None:
            values["fee"] = float(update["fee"])
            frappe.db.set_value("Sales Invoice", update["invoice"],
                                "custom_ec_fee", float(update["fee"]))
        ship.db_set(values)


@frappe.whitelist(methods=["POST"])
def apply_statuses(review):
    frappe.only_for(["Accounts Manager", "System Manager"])
    rows = _statement(review, "PostEx")
    shipments = _shipments(rows)
    settled, deducted = history(sorted(shipments), "")
    updates, exceptions = plan_status_sync(rows, shipments, settled, deducted)
    _apply(updates)
    return dict(updated=len(updates), exceptions=exceptions)


def plan_payout(rows, shipments, settled, outstanding):
    """Delivered, unsettled, positive-COD rows ready for a payout draft."""
    collections, exceptions = [], []
    for cn, row in rows.items():
        if map_status(row["status"]) != "Delivered" or not row["cod"]:
            continue
        ship = shipments.get(cn)
        if not ship:
            exceptions.append(dict(cn=cn, issue="No matching shipment"))
        elif getattr(ship, "historical_review", None) or ship.terms == "Historical":
            exceptions.append(dict(cn=cn, issue="Historical shipment"))
        elif cn in settled:
            exceptions.append(dict(cn=cn, issue="Already settled"))
        elif ship.return_received:
            exceptions.append(dict(cn=cn, issue="Physical return recorded"))
        elif money(ship.cod) != row["cod"]:
            exceptions.append(dict(cn=cn, issue="COD mismatch"))
        elif outstanding.get(ship.invoice) is None or money(outstanding[ship.invoice]) != row["cod"]:
            exceptions.append(dict(cn=cn, issue="Invoice balance does not match COD"))
        else:
            collections.append(cn)
    return sorted(collections), exceptions


def courier_tax_defaults(courier):
    """Withholding defaults copied exactly from the courier's own settings.

    Each courier sets its own percentages on EC Courier, so a legitimate
    0% rate and calculate_tax switched off must survive into the draft
    instead of being replaced by PostEx's 2% + 2%. With calculate_tax
    off, the settlement's withholding amounts stay manual (editable).
    """
    return dict(
        calculate_tax=1 if getattr(courier, "calculate_tax", 0) else 0,
        income_rate=getattr(courier, "income_rate", None) or 0,
        sales_rate=getattr(courier, "sales_rate", None) or 0,
    )


@frappe.whitelist(methods=["POST"])
def create_payout_draft(review, payment_id=None, posting_date=None):
    frappe.only_for(["Accounts Manager", "System Manager"])
    frappe.has_permission("EC Settlement", ptype="create", throw=True)
    rows = _statement(review, "PostEx")
    shipments = _shipments(rows)
    settled, deducted = history(sorted(shipments), "")
    updates, _ = plan_status_sync(rows, shipments, settled, deducted)
    _apply(updates)
    for update in updates:
        shipments[update["cn"]].status = update["status"]
    invoices = sorted({ship.invoice for ship in shipments.values()})
    sales = frappe.get_list("Sales Invoice", filters={"name": ["in", invoices]},
                            fields=["name", "outstanding_amount"], limit_page_length=0) if invoices else []
    outstanding = {sale.name: sale.outstanding_amount for sale in sales}
    collections, exceptions = plan_payout(rows, shipments, settled, outstanding)
    if not collections:
        frappe.throw("No delivered, unsettled COD parcels in this file are ready for payout.")
    courier = frappe.get_doc("EC Courier", "PostEx")
    doc = frappe.new_doc("EC Settlement")
    doc.update(dict(
        courier="PostEx",
        payment_id=(payment_id or "").strip() or f"DRAFT-{review}",
        posting_date=posting_date or nowdate(),
        received=0,
        **courier_tax_defaults(courier),
    ))
    for cn in collections:
        doc.append("collections", dict(shipment=cn))
    doc.insert()
    return dict(settlement=doc.name, collections=len(collections),
                gross=doc.gross, income_wh=doc.income_wh, sales_wh=doc.sales_wh,
                expected=doc.expected, statuses_updated=len(updates),
                exceptions=exceptions)
