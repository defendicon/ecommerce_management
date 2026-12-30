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
