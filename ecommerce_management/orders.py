"""Shopify order dialog API: list pending orders and import confirmed ones.

Import creates a submitted Sales Order against the configured Shopify
customer. Amounts are always re-fetched from Shopify, never taken from the
browser. Nothing here contacts the buyer; WhatsApp confirmation stays manual.
"""
import re
from decimal import Decimal

import frappe
from frappe.utils import add_days, nowdate

from .bundles import expand
from .shopify import access_token, fetch_order, fetch_orders


def _settings():
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Complete EC Settings first.")
    if not cfg.get("shopify_store_url"):
        frappe.throw("Set the Shopify store URL in EC Settings.")
    return cfg


def _token(cfg):
    def password(field):
        # An unset Password field has no stored secret; Frappe raises
        # "Password not found" for it, so treat empty as missing.
        if not cfg.get(field) or not hasattr(cfg, "get_password"):
            return None
        try:
            return cfg.get_password(field, raise_exception=False)
        except TypeError:
            return cfg.get_password(field)

    try:
        return access_token(cfg.shopify_store_url, cfg.get("shopify_client_id"),
                            password("shopify_client_secret"),
                            password("shopify_access_token"))
    except ValueError as error:
        frappe.throw(str(error))


def cutover_date(cfg):
    """Pre-cutover boundary for old Shopify orders, or None.

    The EC Settings Shopify Cutover Date wins; when it is empty the
    latest Historical Clearance cutover date is used, so closing the
    past once also marks old orders. No date anywhere means no marking.
    """
    value = str(cfg.get("shopify_cutover_date") or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    try:
        if frappe.get_meta("EC Booking Review").has_field("cutover_date"):
            rows = frappe.get_list(
                "EC Booking Review",
                filters={"cutover_date": ["is", "set"]},
                fields=["cutover_date"], order_by="modified desc",
                limit_page_length=1)
            value = str(rows[0].cutover_date or "")[:10] if rows else ""
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return value
    except Exception:
        pass
    return None


def is_old_order(order, cutover):
    """True when the order was created before the cutover date."""
    if not cutover:
        return False
    created = str(order.get("created_at") or "")[:10]
    boundary = str(cutover)[:10]
    return (bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", created))
            and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", boundary))
            and created < boundary)


def _public(order, imported, cutover=None):
    return dict(
        id=order["id"], name=order["name"], created_at=order["created_at"],
        financial_status=order["financial_status"],
        fulfillment_status=order["fulfillment_status"],
        buyer=order["buyer"], phone=order["phone"], city=order["city"],
        items_count=order["items_count"], shipping=str(order["shipping"]),
        total=str(order["total"]), currency=order["currency"],
        already_imported=order["id"] in imported,
        sales_order=imported.get(order["id"]),
        old=is_old_order(order, cutover),
        cutover_date=cutover,
    )


@frappe.whitelist(methods=["POST"])
def list_shopify_orders(limit=50):
    frappe.has_permission("Sales Order", ptype="create", throw=True)
    cfg = _settings()
    try:
        orders = fetch_orders(cfg.shopify_store_url, _token(cfg),
                              cfg.get("shopify_api_version"), limit=limit)
    except ValueError as error:
        frappe.throw(str(error))
    imported = {}
    if orders:
        rows = frappe.get_list("Sales Order",
                               filters={"custom_ec_shopify_order_id": ["in", [o["id"] for o in orders]]},
                               fields=["name", "custom_ec_shopify_order_id"],
                               limit_page_length=len(orders))
        imported = {row.custom_ec_shopify_order_id: row.name for row in rows}
    cutover = cutover_date(cfg)
    return [_public(order, imported, cutover) for order in orders]


def _item_code(cfg, order, line):
    # Identity is the SKU: Shopify variant SKU == ERP Item code. Older
    # orders may still carry an empty SKU from before product sync wrote
    # one back, so fall back to the linked Shopify variant ID next.
    sku = line["sku"]
    if sku and frappe.db.exists("Item", sku):
        return sku
    variant_id = line.get("variant_id")
    if variant_id:
        linked = frappe.db.get_value(
            "Item", {"custom_ec_shopify_variant_id": variant_id}, "name")
        if linked:
            return linked
    if cfg.get("fallback_item"):
        return cfg.fallback_item
    frappe.throw(f"Order {order['name']}: no Item with code {sku or '(empty SKU)'} "
                 f"for {line['title']}. Run Shopify Products sync on the Item list, "
                 "create the item, set a bundle recipe on the Shopify SKU for "
                 "combos, or set a fallback item in EC Settings.")


def _bundle_by(field, value):
    if not value:
        return None
    name = frappe.db.get_value("EC Product Bundle",
                               {field: value, "enabled": 1}, "name")
    return frappe.get_doc("EC Product Bundle", name) if name else None


def _bundle_for_line(line):
    """Enabled recipe keyed by the Shopify combo SKU, then variant ID.

    Keying by SKU means no ERP Item has to exist for the combo itself, so
    combo items do not pile up in the Item list. The variant ID covers
    orders whose line SKU is empty or was changed after ordering.
    """
    return (_bundle_by("shopify_sku", line.get("sku"))
            or _bundle_by("shopify_variant_id", line.get("variant_id")))


def _bundle(item_code):
    """Legacy recipe keyed by an ERP combo Item, or None."""
    return _bundle_by("parent_item", item_code)


def _order_doc(cfg, order):
    if order["currency"] and order["currency"] != "PKR":
        frappe.throw(f"Order {order['name']} is in {order['currency']}; only PKR is supported.")
    delivery_date = add_days(nowdate(), 3)
    items, computed = [], Decimal(0)
    for line in order["items"]:
        net = line["rate"] * line["quantity"] - line["discount"]
        if net < 0:
            frappe.throw(f"Order {order['name']}: discount exceeds the line total.")
        rate = (net / line["quantity"]).quantize(Decimal(".01"))
        title = line["title"] + (f" ({line['variant']})" if line["variant"] else "")
        # Bundle first, by Shopify SKU/variant: a combo needs no ERP Item.
        # Legacy recipes keyed by a combo Item still apply after the line
        # resolves to that item.
        bundle = _bundle_for_line(line)
        item_code = None
        if bundle is None:
            item_code = _item_code(cfg, order, line)
            bundle = _bundle(item_code)
        if bundle is None:
            computed += rate * line["quantity"]
            rows = [(item_code, Decimal(str(line["quantity"])), rate, title)]
        else:
            # Combo with free gifts: the main component carries the full
            # Shopify line amount, gifts import at 0, and stock leaves for
            # every component on the Delivery Note. The combo itself is
            # not a Sales Order line and needs no ERP Item.
            bundle_key = (getattr(bundle, "shopify_sku", None)
                          or getattr(bundle, "parent_item", None)
                          or line.get("sku") or item_code)
            rows = []
            for comp_item, comp_qty, comp_amount, is_gift in expand(
                    bundle_key, bundle.components, line["quantity"],
                    rate * line["quantity"]):
                comp_rate = ((comp_amount / comp_qty).quantize(Decimal(".01"))
                             if comp_amount else Decimal(0))
                computed += comp_rate * comp_qty
                rows.append((comp_item, comp_qty, comp_rate,
                             f"Free gift with {title}" if is_gift else title))
        for code, qty, row_rate, description in rows:
            item = dict(item_code=code,
                        qty=float(qty) if qty != qty.to_integral_value() else int(qty),
                        rate=float(row_rate), delivery_date=delivery_date,
                        description=description)
            if cfg.get("dispatch_warehouse"):
                item["warehouse"] = cfg.dispatch_warehouse
            items.append(item)
    if order["shipping"] > 0:
        if not cfg.get("shipping_item"):
            frappe.throw(f"Order {order['name']} has shipping charges. "
                         "Set a shipping item in EC Settings before importing.")
        shipping = dict(item_code=cfg.shipping_item, qty=1, rate=float(order["shipping"]),
                        delivery_date=delivery_date)
        if cfg.get("dispatch_warehouse"):
            shipping["warehouse"] = cfg.dispatch_warehouse
        items.append(shipping)
        computed += order["shipping"]
    if abs(computed - order["total"]) > Decimal("1"):
        frappe.throw(f"Order {order['name']}: ERP total PKR {computed} does not match "
                     f"Shopify total PKR {order['total']}. Check taxes, discounts and item prices.")
    doc = frappe.new_doc("Sales Order")
    doc.update(dict(
        company=cfg.company, customer=cfg.customer, currency="PKR",
        transaction_date=nowdate(), delivery_date=delivery_date, order_type="Sales",
        custom_ec_shopify_order_id=order["id"], custom_ec_shopify_order_name=order["name"],
        custom_ec_buyer=order["buyer"], custom_ec_phone=order["phone"],
        custom_ec_address=order["address"],
        remarks=order["note"] or None,
    ))
    for item in items:
        doc.append("items", item)
    return doc


@frappe.whitelist(methods=["POST"])
def import_shopify_orders(order_ids, confirm_old=0):
    frappe.has_permission("Sales Order", ptype="create", throw=True)
    ids = frappe.parse_json(order_ids) if isinstance(order_ids, str) else order_ids
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 20
            or len({str(i) for i in ids}) != len(ids)):
        frappe.throw("Select 1 to 20 distinct Shopify orders.")
    cfg = _settings()
    token = _token(cfg)
    cutover = cutover_date(cfg)
    fetched = []
    for order_id in ids:
        existing = frappe.db.get_value("Sales Order",
                                       {"custom_ec_shopify_order_id": str(order_id)}, "name")
        if existing:
            frappe.throw(f"Shopify order {order_id} is already imported as {existing}.")
        try:
            order = fetch_order(cfg.shopify_store_url, token,
                                cfg.get("shopify_api_version"), order_id)
        except ValueError as error:
            frappe.throw(str(error))
        fetched.append(order)
    old = [order for order in fetched if is_old_order(order, cutover)]
    if old and str(confirm_old).lower() not in ("1", "true", "yes"):
        frappe.throw(
            "These orders were created before the cutover date "
            f"{cutover} and are marked Old: "
            + ", ".join(order["name"] for order in old)
            + ". They may already be delivered/cleared from before the "
              "new process. Confirm explicitly to import them, or "
              "fulfil/archive them in Shopify instead.")
    docs = [(order, _order_doc(cfg, order)) for order in fetched]
    created = []
    for order, doc in docs:
        doc.insert()
        doc.submit()
        created.append(dict(id=order["id"], name=order["name"], sales_order=doc.name))
    return created
