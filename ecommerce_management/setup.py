def install():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    import frappe

    seed_couriers(frappe)
    for kind in ("EC Shipment", "EC Settlement", "EC Booking Review"):
        table = frappe.qb.DocType(kind)
        frappe.qb.update(table).set(table.courier, "PostEx").where(
            table.courier.isnull() | (table.courier == "")).run()

    fields = []
    previous = "customer"
    for key, label, kind in [
        ("order", "Shopify Order ID", "Data"),
        ("buyer", "Online Buyer", "Data"),
        ("phone", "Online Phone", "Data"),
        ("cn", "Courier Tracking Number", "Data"),
        ("fee", "Booking Charges (PKR)", "Currency"),
        ("terms", "Booking Terms", "Select"),
    ]:
        name = "custom_ec_" + key
        field = dict(fieldname=name, label=label, fieldtype=kind, insert_after=previous,
                     no_copy=1, in_standard_filter=int(kind == "Data"))
        if key == "terms":
            field["options"] = "\nCredit\nPaid at booking\nAlready Accounted"
        if key in ("cn", "fee", "terms"):
            field["allow_on_submit"] = 1
        fields.append(field)
        previous = name
    create_custom_fields({"Sales Invoice": fields}, update=True)


def preflight():
    import frappe

    for name in ("EC Courier", "EC Settings", "EC Shipment", "EC Settlement", "EC COD Line",
                 "EC Cutting Line", "EC Booking Review"):
        if frappe.db.exists("DocType", name):
            frappe.throw(f"Existing DocType {name}. Review before installing.")
    meta = frappe.get_meta("Sales Invoice")
    for key in ("order", "buyer", "phone", "cn", "fee", "terms"):
        if meta.has_field("custom_ec_" + key):
            frappe.throw(f"Existing custom_ec_{key} field. Review before installing.")
    for kind, name in (("Report", "EC COD Overview"), ("Workspace", "Ecommerce Management")):
        if frappe.db.exists(kind, name):
            frappe.throw(f"Existing {kind} {name}. Review before installing.")


def verify_install():
    import frappe

    for name in ("EC Courier", "EC Settings", "EC Shipment", "EC Settlement", "EC COD Line",
                 "EC Cutting Line", "EC Booking Review"):
        if not frappe.get_meta(name).fields:
            raise RuntimeError(name)
    meta = frappe.get_meta("Sales Invoice")
    for key in ("order", "buyer", "phone", "cn", "fee", "terms"):
        if not meta.has_field("custom_ec_" + key):
            raise RuntimeError("Missing invoice field " + key)
    for kind, name in (("Report", "EC COD Overview"), ("Workspace", "Ecommerce Management")):
        if not frappe.db.exists(kind, name):
            raise RuntimeError("Missing " + name)
    for key in ("cn", "fee", "terms"):
        if not meta.get_field("custom_ec_" + key).allow_on_submit:
            raise RuntimeError("Refresh EC invoice fields with ecommerce_management.setup.install")
    if not frappe.get_meta("EC Shipment").has_field("historical_review"):
        raise RuntimeError("Reload the EC Shipment DocType")
    if (not frappe.get_meta("EC Shipment").has_field("booking_journal")
            or "Already Accounted" not in meta.get_field("custom_ec_terms").options.splitlines()):
        raise RuntimeError("Refresh EC Shipment and Sales Invoice fields")
    for field in ("voucher_cutting", "calculate_tax", "income_rate", "sales_rate"):
        if field != "voucher_cutting" and not frappe.get_meta("EC Courier").has_field(field):
            raise RuntimeError("Reload EC Courier")
        if not frappe.get_meta("EC Settlement").has_field(field):
            raise RuntimeError("Reload EC Settlement")
    if not frappe.get_meta("EC Booking Review").has_field("parcel_review"):
        raise RuntimeError("Reload EC Booking Review")
    cfg = frappe.get_single("EC Settings")
    for kind in ("EC Shipment", "EC Settlement", "EC Booking Review"):
        if not frappe.get_meta(kind).has_field("courier") or frappe.db.exists(kind, {"courier": ["is", "not set"]}):
            raise RuntimeError("Incomplete courier migration for " + kind)
    if not cfg.default_courier or not frappe.db.exists("EC Courier", cfg.default_courier):
        raise RuntimeError("Check default courier")
    from ecommerce_management import __version__
    return dict(version=__version__, default_courier=cfg.default_courier, site=frappe.local.site, schema="OK", posting=int(cfg.enable_cod_posting or 0),
                sync=int(cfg.enable_status_sync or 0))


def seed_couriers(frappe):
    """Frappe validates singleton links before after_install, so seed before setting the link."""
    for courier in ("PostEx", "TCS"):
        if not frappe.db.exists("EC Courier", courier):
            frappe.get_doc(dict(doctype="EC Courier", courier_name=courier, enabled=1)).insert()
    if not frappe.db.get_single_value("EC Settings", "default_courier"):
        frappe.db.set_single_value("EC Settings", "default_courier", "PostEx")
