"""Shopify Admin REST client and order normalization.

Pure module: no Frappe import, so parsing is unit-testable without a bench.
The access token is passed in by the caller and is never logged or returned.
"""
import json
import re
import time
from decimal import Decimal, InvalidOperation
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlparse

MAX_RESPONSE = 2_000_000
DEFAULT_API_VERSION = "2025-01"


def store_host(store_url):
    """Return the bare myshopify host for a configured store URL."""
    value = str(store_url or "").strip()
    if not value:
        raise ValueError("Set the Shopify store URL in EC Settings.")
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", host):
        raise ValueError("Check the Shopify store URL in EC Settings.")
    return host


def api_version(value):
    version = str(value or "").strip() or DEFAULT_API_VERSION
    if not re.fullmatch(r"\d{4}-\d{2}", version):
        raise ValueError("Check the Shopify API version in EC Settings (for example 2025-01).")
    return version


def _error_detail(body):
    """Extract Shopify's own error message, without echoing payload data."""
    try:
        payload = json.loads(body)
    except (ValueError, TypeError):
        return ""
    errors = payload.get("errors") if isinstance(payload, dict) else None
    if isinstance(errors, str):
        detail = errors
    elif isinstance(errors, dict):
        detail = "; ".join(f"{key}: {', '.join(map(str, value)) if isinstance(value, list) else value}"
                           for key, value in errors.items())
    elif isinstance(errors, list):
        detail = "; ".join(map(str, errors))
    else:
        return ""
    return " Shopify said: " + detail.strip()[:300]


def exchange_token(store_url, client_id, client_secret, *, now=None,
                   connection_factory=HTTPSConnection):
    """Exchange Dev Dashboard client credentials for a short-lived token.

    Returns (access_token, expires_at_epoch). Secrets are never logged.
    """
    if not client_id or not client_secret:
        raise ValueError("Set the Shopify Client ID and Client secret in EC Settings.")
    body = urlencode(dict(grant_type="client_credentials",
                          client_id=client_id, client_secret=client_secret))
    connection = connection_factory(store_host(store_url), timeout=20)
    try:
        connection.request("POST", "/admin/oauth/access_token", body=body, headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        })
        response = connection.getresponse()
        payload = response.read(MAX_RESPONSE + 1)
        if len(payload) > MAX_RESPONSE:
            raise ValueError("Shopify response was too large.")
        if response.status != 200:
            raise ValueError(f"Shopify rejected the app credentials (HTTP {response.status}). "
                             "Check the Client ID, Client secret and app installation.")
        data = json.loads(payload)
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith(("Shopify", "Set ", "Check ")):
            raise
        raise ValueError("Could not reach Shopify. Check the store URL and network.")
    finally:
        connection.close()
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        raise ValueError("Shopify sent an unexpected token response.")
    try:
        expires_in = int(data.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0
    issued = time.time() if now is None else now
    return token, issued + (expires_in if expires_in > 0 else 3600)


class TokenCache:
    """In-memory token cache keyed by store and client ID."""

    def __init__(self):
        self._entries = {}

    def get(self, store_url, client_id=None, client_secret=None, static_token=None, *,
            now=None, connection_factory=HTTPSConnection):
        if client_id and client_secret:
            moment = time.time() if now is None else now
            key = (store_host(store_url), client_id)
            cached = self._entries.get(key)
            if cached and cached[1] - 60 > moment:
                return cached[0]
            token, expires_at = exchange_token(
                store_url, client_id, client_secret, now=moment,
                connection_factory=connection_factory)
            self._entries[key] = (token, expires_at)
            return token
        if static_token:
            return static_token
        raise ValueError("Set the Shopify Client ID and Client secret in EC Settings "
                         "(or a legacy static access token).")


_TOKEN_CACHE = TokenCache()


def access_token(store_url, client_id=None, client_secret=None, static_token=None, **kwargs):
    """Return a usable Admin API token from client credentials or a legacy token."""
    return _TOKEN_CACHE.get(store_url, client_id, client_secret, static_token, **kwargs)


def _amount(value, label):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Shopify sent an invalid {label}.")
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal(".01")):
        raise ValueError(f"Shopify sent an invalid {label}.")
    return amount


def _text(value, limit=300):
    return str(value or "").strip()[:limit]


def normalize_order(raw):
    """Normalize one Shopify REST order dict into the fields the app uses."""
    if not isinstance(raw, dict) or not raw.get("id"):
        raise ValueError("Shopify sent an order without an ID.")
    shipping_address = raw.get("shipping_address") or {}
    billing_address = raw.get("billing_address") or {}
    customer = raw.get("customer") or {}
    address = shipping_address or billing_address
    buyer = _text(address.get("name") or " ".join(
        part for part in (_text(customer.get("first_name")), _text(customer.get("last_name"))) if part))
    phone = _text(address.get("phone") or customer.get("phone") or raw.get("phone"), 40)
    address_lines = [address.get("address1"), address.get("address2"), address.get("city"),
                     address.get("province"), address.get("zip"), address.get("country")]
    items = []
    for line in raw.get("line_items") or []:
        if not isinstance(line, dict):
            raise ValueError("Shopify sent an invalid line item.")
        quantity = line.get("quantity")
        if not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Shopify sent an invalid line quantity.")
        discount = sum((_amount(d.get("amount"), "discount")
                        for d in line.get("discount_allocations") or []), Decimal(0))
        items.append(dict(
            sku=_text(line.get("sku"), 140),
            variant_id=str(line.get("variant_id") or ""),
            product_id=str(line.get("product_id") or ""),
            title=_text(line.get("title")),
            variant=_text(line.get("variant_title")),
            quantity=quantity,
            rate=_amount(line.get("price"), "line price"),
            discount=discount,
        ))
    if not items:
        raise ValueError("Shopify order has no line items.")
    shipping = sum((_amount(s.get("price"), "shipping price")
                    for s in raw.get("shipping_lines") or []), Decimal(0))
    return dict(
        id=str(raw["id"]),
        name=_text(raw.get("name"), 40) or ("#" + str(raw.get("order_number") or raw["id"])),
        created_at=_text(raw.get("created_at"), 40),
        financial_status=_text(raw.get("financial_status"), 40),
        fulfillment_status=_text(raw.get("fulfillment_status"), 40) or "unfulfilled",
        buyer=buyer,
        phone=phone,
        address=", ".join(_text(part) for part in address_lines if _text(part)),
        city=_text(address.get("city")),
        items=items,
        items_count=sum(item["quantity"] for item in items),
        shipping=shipping,
        total=_amount(raw.get("total_price"), "order total"),
        currency=_text(raw.get("currency"), 10).upper(),
        note=_text(raw.get("note"), 500),
    )


def fetch_orders(store_url, token, version=None, *, limit=50, connection_factory=HTTPSConnection):
    """Fetch open, unfulfilled orders, newest first. Returns normalized orders."""
    if not token:
        raise ValueError("Shopify is not connected. Check EC Settings.")
    limit = max(1, min(int(limit or 50), 100))
    query = urlencode(dict(status="open", fulfillment_status="unfulfilled",
                           limit=limit, order="created_at desc"))
    path = f"/admin/api/{api_version(version)}/orders.json?{query}"
    connection = connection_factory(store_host(store_url), timeout=20)
    try:
        connection.request("GET", path, headers={
            "X-Shopify-Access-Token": token,
            "Accept": "application/json",
        })
        response = connection.getresponse()
        body = response.read(MAX_RESPONSE + 1)
        if len(body) > MAX_RESPONSE:
            raise ValueError("Shopify response was too large.")
        if response.status != 200:
            raise ValueError(f"Shopify rejected the request (HTTP {response.status})."
                             + _error_detail(body))
        payload = json.loads(body)
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith(("Shopify", "Set ", "Check ")):
            raise
        raise ValueError("Could not reach Shopify. Check the store URL and network.")
    finally:
        connection.close()
    orders = payload.get("orders") if isinstance(payload, dict) else None
    if not isinstance(orders, list):
        raise ValueError("Shopify sent an unexpected response.")
    return [normalize_order(order) for order in orders]


def fetch_order(store_url, token, version, order_id, *, connection_factory=HTTPSConnection):
    """Fetch one order by ID so imports never trust dialog-supplied amounts."""
    if not token:
        raise ValueError("Shopify is not connected. Check EC Settings.")
    if not re.fullmatch(r"\d{1,30}", str(order_id or "")):
        raise ValueError("Choose a valid Shopify order.")
    path = f"/admin/api/{api_version(version)}/orders/{order_id}.json"
    connection = connection_factory(store_host(store_url), timeout=20)
    try:
        connection.request("GET", path, headers={
            "X-Shopify-Access-Token": token,
            "Accept": "application/json",
        })
        response = connection.getresponse()
        body = response.read(MAX_RESPONSE + 1)
        if len(body) > MAX_RESPONSE:
            raise ValueError("Shopify response was too large.")
        if response.status != 200:
            raise ValueError(f"Shopify rejected the request (HTTP {response.status})."
                             + _error_detail(body))
        payload = json.loads(body)
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith(("Shopify", "Set ", "Check ", "Choose")):
            raise
        raise ValueError("Could not reach Shopify. Check the store URL and network.")
    finally:
        connection.close()
    order = payload.get("order") if isinstance(payload, dict) else None
    if not isinstance(order, dict):
        raise ValueError("Shopify sent an unexpected response.")
    return normalize_order(order)


def suggested_sku(title, variant_title="", taken=()):
    """Deterministic SKU suggestion for a variant that has none.

    Built from the product (and non-default variant) title words, uppercased
    and hyphenated, then made unique against ``taken`` with a numeric suffix.
    The user always confirms or edits the suggestion before it is used; a
    title is never used as identity by itself.
    """
    def slug(text, limit):
        words = re.findall(r"[A-Za-z0-9]+", str(text or "").upper())
        return "-".join(words)[:limit].strip("-")

    base = slug(title, 32) or "ITEM"
    variant = slug(variant_title, 16)
    if variant and variant not in ("DEFAULT-TITLE", "DEFAULT"):
        base = (base + "-" + variant)[:48].strip("-")
    used = {str(value).strip().upper() for value in taken if str(value or "").strip()}
    candidate, suffix = base, 2
    while candidate.upper() in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def normalize_product(raw):
    """Normalize one Shopify REST product dict into the fields the app uses."""
    if not isinstance(raw, dict) or not raw.get("id"):
        raise ValueError("Shopify sent a product without an ID.")
    variants = []
    for variant in raw.get("variants") or []:
        if not isinstance(variant, dict) or not variant.get("id"):
            raise ValueError("Shopify sent a product variant without an ID.")
        quantity = variant.get("inventory_quantity")
        variants.append(dict(
            id=str(variant["id"]),
            title=_text(variant.get("title")),
            sku=_text(variant.get("sku"), 140),
            price=_amount(variant.get("price"), "variant price"),
            inventory_quantity=quantity if isinstance(quantity, int) else None,
            barcode=_text(variant.get("barcode"), 140),
        ))
    if not variants:
        raise ValueError("Shopify sent a product without variants.")
    return dict(
        id=str(raw["id"]),
        title=_text(raw.get("title")),
        status=_text(raw.get("status"), 40),
        variants=variants,
    )


def _call(store_url, token, method, path, body=None, *, connection_factory=HTTPSConnection):
    """One bounded Admin API call. Returns (payload dict, response headers)."""
    if not token:
        raise ValueError("Shopify is not connected. Check EC Settings.")
    connection = connection_factory(store_host(store_url), timeout=20)
    try:
        headers = {"X-Shopify-Access-Token": token, "Accept": "application/json"}
        payload = None
        if body is not None:
            payload = json.dumps(body)
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("Shopify response was too large.")
        if response.status not in (200, 201):
            raise ValueError(f"Shopify rejected the request (HTTP {response.status})."
                             + _error_detail(raw))
        data = json.loads(raw) if raw else {}
        getheader = getattr(response, "getheader", None)
        link = getheader("Link") if callable(getheader) else None
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith(("Shopify", "Set ", "Check ")):
            raise
        raise ValueError("Could not reach Shopify. Check the store URL and network.")
    finally:
        connection.close()
    if not isinstance(data, dict):
        raise ValueError("Shopify sent an unexpected response.")
    return data, link


def _next_page_info(link_header):
    """Extract the rel="next" page_info cursor from a Shopify Link header."""
    for part in str(link_header or "").split(","):
        match = re.search(r"<([^>]+)>\s*;\s*rel=\"next\"", part)
        if match:
            query = urlparse(match.group(1)).query
            for pair in query.split("&"):
                if pair.startswith("page_info="):
                    from urllib.parse import unquote
                    return unquote(pair.split("=", 1)[1])
    return None


def fetch_products(store_url, token, version=None, *, max_products=1000,
                   connection_factory=HTTPSConnection):
    """Fetch products with variants, following page_info cursors.

    Shopify returns at most 250 products per page; fetching stops after
    ``max_products`` (default 1000) so a huge catalogue cannot stall the
    dialog. Returns normalized products in Shopify's order.
    """
    max_products = max(1, min(int(max_products or 1000), 2500))
    products, page_info = [], None
    while len(products) < max_products:
        query = {"limit": 250, "fields": "id,title,status,variants"}
        if page_info:
            query = {"limit": 250, "page_info": page_info}
        path = f"/admin/api/{api_version(version)}/products.json?{urlencode(query)}"
        payload, link = _call(store_url, token, "GET", path,
                              connection_factory=connection_factory)
        rows = payload.get("products")
        if not isinstance(rows, list):
            raise ValueError("Shopify sent an unexpected response.")
        products.extend(normalize_product(row) for row in rows)
        page_info = _next_page_info(link)
        if not page_info or not rows:
            break
    return products[:max_products]


def _shopify_id(value, label):
    if not re.fullmatch(r"\d{1,30}", str(value or "")):
        raise ValueError(f"Choose a valid Shopify {label}.")
    return str(value)


def _clean_sku(sku):
    value = _text(sku, 140)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,139}", value):
        raise ValueError("SKU must start with a letter or number and contain only "
                         "letters, numbers, dots, underscores, slashes or hyphens.")
    return value


def update_variant(store_url, token, version, variant_id, *, sku=None, price=None,
                   connection_factory=HTTPSConnection):
    """Write SKU and/or price back to one Shopify variant (write_products)."""
    variant = {"id": int(_shopify_id(variant_id, "variant"))}
    if sku is not None:
        variant["sku"] = _clean_sku(sku)
    if price is not None:
        variant["price"] = str(_amount(price, "variant price"))
    if len(variant) == 1:
        raise ValueError("Nothing to update on the Shopify variant.")
    path = f"/admin/api/{api_version(version)}/variants/{variant['id']}.json"
    payload, _ = _call(store_url, token, "PUT", path, {"variant": variant},
                       connection_factory=connection_factory)
    row = payload.get("variant")
    if not isinstance(row, dict) or str(row.get("id")) != str(variant["id"]):
        raise ValueError("Shopify sent an unexpected variant response.")
    return row


def create_product(store_url, token, version, *, title, sku, price,
                   connection_factory=HTTPSConnection):
    """Create a draft Shopify product with one variant (write_products).

    Draft status is deliberate: pushing from ERP never publishes to the
    storefront by surprise; the merchant activates it in Shopify admin.
    """
    title = _text(title)
    if not title:
        raise ValueError("Enter a product title before pushing to Shopify.")
    body = {"product": {"title": title, "status": "draft", "variants": [
        {"sku": _clean_sku(sku), "price": str(_amount(price, "variant price"))}]}}
    path = f"/admin/api/{api_version(version)}/products.json"
    payload, _ = _call(store_url, token, "POST", path, body,
                       connection_factory=connection_factory)
    return normalize_product(payload.get("product"))


def update_product(store_url, token, version, product_id, *, title,
                   connection_factory=HTTPSConnection):
    """Update a Shopify product title (write_products)."""
    title = _text(title)
    if not title:
        raise ValueError("Enter a product title before pushing to Shopify.")
    product_id = _shopify_id(product_id, "product")
    path = f"/admin/api/{api_version(version)}/products/{product_id}.json"
    payload, _ = _call(store_url, token, "PUT", path,
                       {"product": {"id": int(product_id), "title": title}},
                       connection_factory=connection_factory)
    return normalize_product(payload.get("product"))
