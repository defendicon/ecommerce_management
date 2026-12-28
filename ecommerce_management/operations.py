import re


def phone_variants(phone):
    """Exact variants of a full Pakistani mobile number. Never use suffix matching."""
    if not isinstance(phone, str) or len(phone) > 32:
        raise ValueError("Enter a full mobile number.")
    compact = re.sub(r"[ ()-]", "", phone)
    match = re.fullmatch(r"(?:0|[+]?92|0092)?(3[0-9]{9})", compact)
    if not match:
        raise ValueError("Enter a Pakistani mobile number starting with 03 or +923.")
    number = match.group(1)
    values = {phone.strip()}
    for prefix in ("0", "+92", "92", "0092", "", "+92 ", "92 "):
        for sep in ("", " ", "-"):
            values.add(prefix + number[:3] + sep + number[3:])
    return sorted(values)


def validate_batch(names, evidence):
    if (not isinstance(names, list) or not 1 <= len(names) <= 50
            or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9-]{5,50}", x) for x in names)
            or len(set(x.lower() for x in names)) != len(names)):
        raise ValueError("Select 1 to 50 distinct shipments.")
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 160:
        raise ValueError("Provide a delivery evidence reference of up to 160 characters.")


def delivery_allowed(ship, sale, settings):
    status = (ship.status or "").lower()
    return (not ship.return_received and not sale.is_return and sale.docstatus == 1
            and sale.company == settings.company and sale.customer == settings.customer
            and sale.custom_ec_cn == ship.name and ship.invoice == sale.name
            and not any(word in status for word in ("return", "origin", "cancel", "rto"))
            and (status != "delivered" or bool(ship.sync_error)))
