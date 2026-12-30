"""Gift bundle recipes: validation and Sales Order line expansion.

A Shopify combo line (main product plus free gifts) imports as component
lines: the single main component carries the full Shopify line amount and
gift components are priced at zero, so the COD total still equals the
Shopify total while stock leaves for every component. The recipe is keyed
by the Shopify combo SKU (legacy recipes may key on a combo Item code), so
no ERP Item has to exist for the combo itself. Pure module: no Frappe
import, so the rules are unit-testable without a bench.
"""
from decimal import Decimal, InvalidOperation


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _qty(value):
    try:
        qty = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError("Bundle component quantities must be numbers above zero.")
    if not qty.is_finite() or qty <= 0:
        raise ValueError("Bundle component quantities must be above zero.")
    return qty


def validate_recipe(bundle_key, components, nested_keys=()):
    """Check one bundle recipe; raise ValueError with an operator message.

    ``bundle_key`` is the Shopify combo SKU (or a legacy combo Item code);
    ``nested_keys`` are SKUs/item codes that already have their own bundle.
    """
    rows = list(components or [])
    if not bundle_key:
        raise ValueError("Enter the Shopify combo SKU for the bundle "
                         "(no ERP combo Item is needed).")
    if not rows:
        raise ValueError("Add at least the main component and one gift component.")
    seen, mains = set(), 0
    for row in rows:
        item = _get(row, "item")
        if not item:
            raise ValueError("Every bundle component needs an item.")
        if item == bundle_key:
            raise ValueError("A bundle component cannot be the combo SKU "
                             "itself; list the real main and gift items.")
        if item in seen:
            raise ValueError(f"Component {item} is listed twice; combine its quantity.")
        seen.add(item)
        _qty(_get(row, "qty"))
        if item in set(nested_keys or ()):
            raise ValueError(f"Component {item} has its own bundle; nested bundles "
                             "are not supported. List its components directly.")
        if not _get(row, "is_gift"):
            mains += 1
    if mains != 1:
        raise ValueError("A bundle needs exactly one main (non-gift) component; "
                         "it carries the full Shopify line price and every "
                         "other component must be ticked as a free gift.")
    return rows


def expand(bundle_key, components, ordered_qty, line_amount):
    """Return [(item, qty, amount, is_gift)] for one ordered combo line.

    The main component amount equals the Shopify line amount exactly;
    gift amounts are zero. Quantities are recipe qty x ordered qty.
    """
    rows = validate_recipe(bundle_key, components)
    ordered = _qty(ordered_qty)
    amount = Decimal(str(line_amount))
    result = []
    for row in rows:
        gift = bool(_get(row, "is_gift"))
        result.append((_get(row, "item"), _qty(_get(row, "qty")) * ordered,
                       Decimal(0) if gift else amount, gift))
    return result
