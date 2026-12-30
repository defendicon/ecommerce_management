"""Shopify <-> ERPNext product sync, keyed by SKU.

Mapping principle: the SKU is the shared identity. A Shopify variant SKU
equals the ERP Item code; names sync in whichever direction the user
explicitly runs, for selected rows only, after a preview. Prices never
sync in either direction: online (Shopify) prices differ from retail
prices, so a Shopify price appears only on imported Sales Order/invoice
lines and is never saved to the Item master, and the ERP retail price is
never pushed to Shopify. Nothing is ever deleted on either side, and
inventory quantities are not synced yet.

Writing to Shopify (SKU write-back for empty-SKU variants, pushing ERP
items) needs the ``write_products`` scope on the Shopify app; listing and
creating ERP items work with ``read_products`` alone.

Combo products with free gifts are handled by EC Product Bundle recipes
keyed by the Shopify combo SKU: such variants classify as bundle-mapped
and no ERP Item is created for the combo, so combo items do not pile up
in the Item list.
"""
from collections import Counter

import frappe

from .orders import _settings, _token
from .shopify import (create_product, fetch_products, suggested_sku,
                      update_product, update_variant)

MAX_ROWS = 500
MAX_SELECTION = 100


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)



def _display_name(product, variant):
    title = product["title"]
    if variant["title"] and variant["title"].lower() not in ("default title", "default"):
        return f"{title} ({variant['title']})"
    return title


def _bundle_summary(bundle):
    parts = []
    for comp in _get(bundle, "components") or []:
        qty = _get(comp, "qty")
        qty = int(qty) if qty and float(qty).is_integer() else qty
        label = f"{_get(comp, 'item')} x{qty}"
        if _get(comp, "is_gift"):
            label += " (gift)"
        parts.append(label)
    return " + ".join(parts)


def classify(products, items, bundles=()):
    """Classify Shopify variants against ERP items. Pure; no Frappe calls.

    ``items`` are dicts/objects with name, item_name and the
    custom_ec_shopify_product_id / custom_ec_shopify_variant_id link fields.
    ``bundles`` are enabled EC Product Bundle recipes (shopify_sku,
    shopify_variant_id, legacy parent_item, components); a variant with a
    recipe classifies as bundle-mapped and needs no ERP combo Item.
    Returns (rows, mapped_item_codes).
    """
    bundle_by_sku, bundle_by_variant = {}, {}
    for bundle in bundles or ():
        for key in (_get(bundle, "shopify_sku"), _get(bundle, "parent_item")):
            if key:
                bundle_by_sku.setdefault(key, bundle)
        variant_id = _get(bundle, "shopify_variant_id")
        if variant_id:
            bundle_by_variant.setdefault(str(variant_id), bundle)
    by_code = {_get(item, "name"): item for item in items}
    by_variant = {}
    for item in items:
        variant_id = _get(item, "custom_ec_shopify_variant_id")
        if variant_id:
            by_variant[str(variant_id)] = item
    sku_counts = Counter(variant["sku"] for product in products
                         for variant in product["variants"] if variant["sku"])
    taken = set(by_code) | {sku for sku in sku_counts}
    rows, mapped = [], set()
    for product in products:
        for variant in product["variants"]:
            sku = variant["sku"]
            linked = by_variant.get(variant["id"])
            by_sku = by_code.get(sku) if sku else None
            row = dict(
                product_id=product["id"], variant_id=variant["id"],
                title=product["title"], variant=variant["title"],
                product_status=product["status"], sku=sku, suggested_sku="",
                price=str(variant["price"]), inventory=variant["inventory_quantity"],
                barcode=variant["barcode"], item_code="", item_name="",
                diff=[], status="", note="", bundle_name="",
                bundle_summary="",
            )
            # A recipe keyed by variant ID identifies this exact variant
            # even when its SKU is empty, changed or duplicated.
            bundle = bundle_by_variant.get(variant["id"])
            if bundle is None and not (sku and sku_counts[sku] > 1):
                bundle = bundle_by_sku.get(sku) if sku else None
            if bundle is not None:
                summary = _bundle_summary(bundle)
                if not sku:
                    suggestion = suggested_sku(product["title"],
                                               variant["title"], taken)
                    taken.add(suggestion)
                    row["suggested_sku"] = suggestion
                row.update(status="bundle_mapped",
                           bundle_name=_get(bundle, "name") or "",
                           bundle_summary=summary,
                           note="Bundle mapped - no ERP item needed. "
                                "On import this expands to: "
                                + (summary or "its recipe components")
                                + ". Main item at full Shopify price, "
                                  "gifts at 0.")
                # A legacy combo Item may still exist; keep it out of the
                # ERP-only push list.
                if by_sku is not None:
                    row.update(item_code=sku,
                               item_name=_get(by_sku, "item_name") or "")
                    mapped.add(sku)
            elif sku and sku_counts[sku] > 1:
                row.update(status="duplicate_sku",
                           note="This SKU is used by more than one Shopify variant. "
                                "Fix the SKUs in Shopify before syncing.")
            elif linked is not None and by_sku is not None and _get(linked, "name") != sku:
                row.update(status="conflict", item_code=_get(linked, "name"),
                           note=f"Variant is linked to Item {_get(linked, 'name')} but its "
                                f"SKU matches Item {sku}. Resolve manually.")
                mapped.add(_get(linked, "name"))
            elif linked is not None or by_sku is not None:
                item = linked if linked is not None else by_sku
                name = _display_name(product, variant)
                row.update(status="mapped", item_code=_get(item, "name"),
                           item_name=_get(item, "item_name") or "")
                # Name diff only: online and retail prices differ on
                # purpose, so a price difference is not a sync diff.
                if (_get(item, "item_name") or "") != name:
                    row["diff"].append("name")
                mapped.add(_get(item, "name"))
            elif sku:
                row.update(status="missing_in_erp",
                           note="No ERP Item with this code yet.")
            else:
                suggestion = suggested_sku(product["title"], variant["title"], taken)
                taken.add(suggestion)
                row.update(status="empty_sku", suggested_sku=suggestion,
                           note="No SKU in Shopify. Confirm a SKU; it is written "
                                "back to Shopify and used as the ERP Item code. "
                                "For a combo, write the SKU back and set a "
                                "bundle recipe on it instead of creating a "
                                "combo item.")
            rows.append(row)
    return rows, mapped


def _bundles():
    """Enabled bundle recipes with component summaries, for classify()."""
    recipes = frappe.get_list(
        "EC Product Bundle", filters={"enabled": 1},
        fields=["name", "shopify_sku", "shopify_variant_id", "parent_item",
                "bundle_title"],
        limit_page_length=1000)
    if not recipes:
        return []
    # Child-table rows have no DocType permissions of their own; the
    # endpoint already checked the caller's permission, so read them
    # with get_all (get_list raises PermissionError for child tables).
    components = frappe.get_all(
        "EC Bundle Component",
        filters={"parent": ["in", [_get(r, "name") for r in recipes]]},
        fields=["parent", "item", "qty", "is_gift"],
        limit_page_length=5000)
    by_parent = {}
    for comp in components:
        by_parent.setdefault(_get(comp, "parent"), []).append(comp)
    return [dict(name=_get(r, "name"), shopify_sku=_get(r, "shopify_sku"),
                 shopify_variant_id=_get(r, "shopify_variant_id"),
                 parent_item=_get(r, "parent_item"),
                 components=by_parent.get(_get(r, "name"), []))
            for r in recipes]


def _bundle_for(sku=None, variant_id=None):
    """Enabled recipe name for a SKU / variant / legacy combo item."""
    for field, value in (("shopify_variant_id", variant_id),
                         ("shopify_sku", sku), ("parent_item", sku)):
        if value:
            name = frappe.db.get_value(
                "EC Product Bundle", {field: value, "enabled": 1}, "name")
            if name:
                return name
    return None


def _erp_items():
    return frappe.get_list(
        "Item",
        fields=["name", "item_name", "is_stock_item", "disabled",
                "custom_ec_shopify_product_id", "custom_ec_shopify_variant_id"],
        limit_page_length=1000)


def _fetch(cfg):
    try:
        return fetch_products(cfg.shopify_store_url, _token(cfg),
                              cfg.get("shopify_api_version"))
    except ValueError as error:
        frappe.throw(str(error))


@frappe.whitelist(methods=["POST"])
def list_product_sync():
    """Preview: Shopify variants classified against ERP, plus ERP-only items."""
    frappe.has_permission("Item", ptype="read", throw=True)
    cfg = _settings()
    products = _fetch(cfg)
    items = _erp_items()
    rows, mapped = classify(products, items, _bundles())
    excluded = {cfg.get("shipping_item"), cfg.get("fallback_item")}
    erp_only = [dict(item_code=_get(item, "name"), item_name=_get(item, "item_name") or "")
                for item in items
                if _get(item, "name") not in mapped
                and _get(item, "is_stock_item") and not _get(item, "disabled")
                and _get(item, "name") not in excluded]
    return dict(rows=rows[:MAX_ROWS], total_rows=len(rows),
                erp_only=erp_only[:MAX_ROWS], total_erp_only=len(erp_only))


def _selection(value, label):
    rows = frappe.parse_json(value) if isinstance(value, str) else value
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SELECTION:
        frappe.throw(f"Select 1 to {MAX_SELECTION} {label}.")
    return rows


def _variant_index(products):
    return {variant["id"]: (product, variant)
            for product in products for variant in product["variants"]}


def _item_group(cfg):
    group = cfg.get("default_item_group")
    if group:
        return group
    if frappe.db.exists("Item Group", "Products"):
        return "Products"
    frappe.throw("Set a Default Item Group in EC Settings before creating items "
                 "from Shopify (no Products item group exists either).")


@frappe.whitelist(methods=["POST"])
def create_items_from_shopify(selection):
    """Create ERP Items for selected Shopify variants, keyed by SKU.

    For empty-SKU variants the confirmed SKU is written back to Shopify
    first (write_products scope); if Shopify rejects it, no ERP item is
    created for that row, so fixing the scope and retrying is clean.
    Existing items are linked, never overwritten.
    """
    frappe.has_permission("Item", ptype="create", throw=True)
    selected = _selection(selection, "Shopify variants")
    cfg = _settings()
    group = _item_group(cfg)
    index = _variant_index(_fetch(cfg))
    token = _token(cfg)
    results, seen = [], set()
    for entry in selected:
        variant_id = str(entry.get("variant_id") or "") if isinstance(entry, dict) else ""
        result = dict(variant_id=variant_id, sku="", item_code="", status="", error="")
        results.append(result)
        try:
            if not variant_id or variant_id in seen:
                frappe.throw("Select distinct Shopify variants.")
            seen.add(variant_id)
            if variant_id not in index:
                frappe.throw("Variant no longer exists in Shopify. Refresh the list.")
            product, variant = index[variant_id]
            override = str(entry.get("sku") or "").strip()
            if variant["sku"] and override and override != variant["sku"]:
                frappe.throw("SKU already set in Shopify; it cannot be renamed here.")
            sku = variant["sku"] or override
            if not sku:
                frappe.throw("Confirm a SKU for this variant first.")
            result["sku"] = sku
            bundle = _bundle_for(sku=sku, variant_id=variant_id)
            if bundle:
                if variant["sku"]:
                    frappe.throw(
                        f"Bundle mapped ({bundle}): this combo expands from "
                        "its recipe on order import, so no ERP combo Item "
                        "is created. Edit the recipe in Product Bundles.")
                # Empty-SKU combo with a recipe (by variant, or pre-created
                # on the confirmed SKU): write the SKU back to Shopify and
                # onto the recipe, but still create no combo Item.
                try:
                    update_variant(cfg.shopify_store_url, token,
                                   cfg.get("shopify_api_version"), variant_id,
                                   sku=sku)
                except ValueError as error:
                    frappe.throw(f"Could not write SKU back to Shopify: {error} "
                                 "Add the write_products scope, release a new app "
                                 "version and re-approve it on the store.")
                frappe.db.set_value("EC Product Bundle", bundle,
                                    "shopify_sku", sku)
                result.update(status="bundle_sku_written")
                continue
            linked = frappe.db.get_value(
                "Item", {"custom_ec_shopify_variant_id": variant_id}, "name")
            if linked and linked != sku:
                frappe.throw(f"Variant is already linked to Item {linked}.")
            if frappe.db.exists("Item", sku):
                frappe.db.set_value("Item", sku, {
                    "custom_ec_shopify_product_id": product["id"],
                    "custom_ec_shopify_variant_id": variant_id})
                result.update(item_code=sku, status="linked_existing")
                continue
            if not variant["sku"]:
                try:
                    update_variant(cfg.shopify_store_url, token,
                                   cfg.get("shopify_api_version"), variant_id, sku=sku)
                except ValueError as error:
                    frappe.throw(f"Could not write SKU back to Shopify: {error} "
                                 "Add the write_products scope, release a new app "
                                 "version and re-approve it on the store.")
            doc = frappe.new_doc("Item")
            # No standard_rate: the Shopify online price must not be
            # saved into the item master (retail price differs).
            doc.update(dict(item_code=sku, item_name=_display_name(product, variant),
                            item_group=group, is_stock_item=1,
                            custom_ec_shopify_product_id=product["id"],
                            custom_ec_shopify_variant_id=variant_id))
            doc.insert()
            result.update(item_code=sku, status="created")
        except Exception as error:  # per-row result; other rows still process
            result.update(status="error", error=str(error)[:300])
    return results


@frappe.whitelist(methods=["POST"])
def update_items_from_shopify(variant_ids):
    """Update ERP item name (never price) from Shopify for mapped variants."""
    frappe.has_permission("Item", ptype="write", throw=True)
    selected = [str(value) for value in _selection(variant_ids, "Shopify variants")]
    cfg = _settings()
    index = _variant_index(_fetch(cfg))
    results = []
    for variant_id in selected:
        result = dict(variant_id=variant_id, item_code="", status="", error="")
        results.append(result)
        try:
            if variant_id not in index:
                frappe.throw("Variant no longer exists in Shopify. Refresh the list.")
            product, variant = index[variant_id]
            bundle = _bundle_for(sku=variant["sku"], variant_id=variant_id)
            if bundle:
                frappe.throw(
                    f"Bundle mapped ({bundle}): combos have no ERP Item to "
                    "update; edit the recipe in Product Bundles instead.")
            code = frappe.db.get_value(
                "Item", {"custom_ec_shopify_variant_id": variant_id}, "name")
            if not code and variant["sku"] and frappe.db.exists("Item", variant["sku"]):
                code = variant["sku"]
            if not code:
                frappe.throw("No mapped ERP Item for this variant yet.")
            doc = frappe.get_doc("Item", code)
            doc.check_permission("write")
            doc.item_name = _display_name(product, variant)
            doc.custom_ec_shopify_product_id = product["id"]
            doc.custom_ec_shopify_variant_id = variant_id
            doc.save()
            result.update(item_code=code, status="updated")
        except Exception as error:
            result.update(status="error", error=str(error)[:300])
    return results


@frappe.whitelist(methods=["POST"])
def push_items_to_shopify(item_codes):
    """Create or update Shopify products from selected ERP Items.

    New products are created as drafts with variant price 0.00; the
    online price is set in Shopify before publishing. Linked items update
    variant SKU only (and the product title for single-variant products).
    An unlinked item whose SKU already exists in Shopify adopts that
    variant. The ERP retail price is never pushed, and an existing
    Shopify variant price is never overwritten. Nothing is deleted.
    """
    frappe.has_permission("Item", ptype="write", throw=True)
    selected = [str(value) for value in _selection(item_codes, "ERP items")]
    if len(set(selected)) != len(selected):
        frappe.throw("Select distinct ERP items.")
    cfg = _settings()
    products = _fetch(cfg)
    index = _variant_index(products)
    by_sku = {}
    for product, variant in index.values():
        if variant["sku"]:
            by_sku.setdefault(variant["sku"], []).append((product, variant))
    token = _token(cfg)
    version = cfg.get("shopify_api_version")
    results = []
    for code in selected:
        result = dict(item_code=code, status="", error="")
        results.append(result)
        try:
            bundle = _bundle_for(sku=code)
            if bundle:
                frappe.throw(
                    f"Bundle mapped ({bundle}): this code is a Shopify combo "
                    "SKU with a recipe, not a product to push. Edit the "
                    "recipe in Product Bundles instead.")
            doc = frappe.get_doc("Item", code)
            doc.check_permission("write")
            variant_id = str(doc.get("custom_ec_shopify_variant_id") or "")
            if variant_id:
                if variant_id not in index:
                    frappe.throw("Linked Shopify variant no longer exists; "
                                 "clear the link fields on the Item to re-push.")
                product, variant = index[variant_id]
                update_variant(cfg.shopify_store_url, token, version, variant_id,
                               sku=code)
                if len(product["variants"]) == 1 and product["title"] != doc.item_name:
                    update_product(cfg.shopify_store_url, token, version,
                                   product["id"], title=doc.item_name)
                result["status"] = "updated"
                continue
            matches = by_sku.get(code) or []
            if len(matches) > 1:
                frappe.throw("This SKU is used by more than one Shopify variant. "
                             "Fix the SKUs in Shopify before syncing.")
            if matches:
                product, variant = matches[0]
                owner = frappe.db.get_value(
                    "Item", {"custom_ec_shopify_variant_id": variant["id"]}, "name")
                if owner and owner != code:
                    frappe.throw(f"Shopify variant is already linked to Item {owner}.")
                # Adopt/link only: never overwrite the Shopify price.
                doc.custom_ec_shopify_product_id = product["id"]
                doc.custom_ec_shopify_variant_id = variant["id"]
                doc.save()
                result["status"] = "linked_existing"
                continue
            created = create_product(cfg.shopify_store_url, token, version,
                                     title=doc.item_name, sku=code, price=0)
            doc.custom_ec_shopify_product_id = created["id"]
            doc.custom_ec_shopify_variant_id = created["variants"][0]["id"]
            doc.save()
            result["status"] = "created_draft"
        except Exception as error:
            result.update(status="error", error=str(error)[:300])
    return results
