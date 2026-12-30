def install():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    import frappe

    seed_couriers(frappe)
    for kind in ("EC Shipment", "EC Settlement", "EC Booking Review"):
        table = frappe.qb.DocType(kind)
        frappe.qb.update(table).set(table.courier, "PostEx").where(
            table.courier.isnull() | (table.courier == "")).run()

    def custom_fields(specs, first="customer"):
        fields, previous = [], first
        for key, label, kind in specs:
            name = "custom_ec_" + key
            field = dict(fieldname=name, label=label, fieldtype=kind, insert_after=previous,
                         no_copy=1, in_standard_filter=int(kind == "Data"))
            if key == "terms":
                field["options"] = "\nCredit\nPaid at booking\nAlready Accounted"
            if key in ("cn", "fee", "terms"):
                field["allow_on_submit"] = 1
            if key in ("shopify_product_id", "shopify_variant_id"):
                # Written by product sync only; identity stays the SKU.
                field["read_only"] = 1
            fields.append(field)
            previous = name
        return fields

    create_custom_fields({
        "Sales Invoice": custom_fields([
            ("order", "Shopify Order ID", "Data"),
            ("buyer", "Online Buyer", "Data"),
            ("phone", "Online Phone", "Data"),
            ("address", "Online Address", "Small Text"),
            ("cn", "Courier Tracking Number", "Data"),
            ("fee", "Booking Charges (PKR)", "Currency"),
            ("terms", "Booking Terms", "Select"),
        ]),
        "Sales Order": custom_fields([
            ("shopify_order_id", "Shopify Order ID", "Data"),
            ("shopify_order_name", "Shopify Order", "Data"),
            ("buyer", "Online Buyer", "Data"),
            ("phone", "Online Phone", "Data"),
            ("address", "Online Address", "Small Text"),
            ("cn", "Courier Tracking Number", "Data"),
        ]),
        "Item": custom_fields([
            ("shopify_product_id", "Shopify Product ID", "Data"),
            ("shopify_variant_id", "Shopify Variant ID", "Data"),
        ], first="item_name"),
    }, update=True)


def preflight():
    import frappe

    for name in ("EC Courier", "EC Settings", "EC Shipment", "EC Settlement", "EC COD Line",
                 "EC Cutting Line", "EC Booking Review", "EC Product Bundle",
                 "EC Bundle Component"):
        if frappe.db.exists("DocType", name):
            frappe.throw(f"Existing DocType {name}. Review before installing.")
    for doctype, keys in (("Sales Invoice", ("order", "buyer", "phone", "address", "cn", "fee", "terms")),
                          ("Sales Order", ("shopify_order_id", "shopify_order_name", "buyer",
                                           "phone", "address", "cn")),
                          ("Item", ("shopify_product_id", "shopify_variant_id"))):
        meta = frappe.get_meta(doctype)
        for key in keys:
            if meta.has_field("custom_ec_" + key):
                frappe.throw(f"Existing custom_ec_{key} field on {doctype}. Review before installing.")
    for kind, name in (("Report", "EC COD Overview"), ("Workspace", "Ecommerce Management"),
                       ("Page", "ec-dashboard")):
        if frappe.db.exists(kind, name):
            frappe.throw(f"Existing {kind} {name}. Review before installing.")


def verify_install():
    import frappe

    for name in ("EC Courier", "EC Settings", "EC Shipment", "EC Settlement", "EC COD Line",
                 "EC Cutting Line", "EC Booking Review", "EC Product Bundle",
                 "EC Bundle Component"):
        if not frappe.get_meta(name).fields:
            raise RuntimeError(name)
    meta = frappe.get_meta("Sales Invoice")
    for key in ("order", "buyer", "phone", "address", "cn", "fee", "terms"):
        if not meta.has_field("custom_ec_" + key):
            raise RuntimeError("Missing invoice field " + key)
    order_meta = frappe.get_meta("Sales Order")
    for key in ("shopify_order_id", "shopify_order_name", "buyer", "phone", "address", "cn"):
        if not order_meta.has_field("custom_ec_" + key):
            raise RuntimeError("Missing Sales Order field " + key + "; run bench migrate")
    item_meta = frappe.get_meta("Item")
    for key in ("shopify_product_id", "shopify_variant_id"):
        if not item_meta.has_field("custom_ec_" + key):
            raise RuntimeError("Missing Item field " + key + "; run bench migrate")
    for field in ("shopify_store_url", "shopify_client_id", "shopify_client_secret",
                  "shopify_access_token", "shopify_api_version", "shopify_cutover_date",
                  "shipping_item", "fallback_item", "default_item_group",
                  "invoice_on_dispatch",
                  "rounding_tolerance", "rounding_account", "dispatch_warehouse"):
        if not frappe.get_meta("EC Settings").has_field(field):
            raise RuntimeError("Reload EC Settings: missing " + field)
    for field in ("sales_order", "delivery_note"):
        if not frappe.get_meta("EC Shipment").has_field(field):
            raise RuntimeError("Reload EC Shipment: missing " + field)
    if not frappe.get_meta("EC Settlement").has_field("rounding"):
        raise RuntimeError("Reload EC Settlement: missing rounding")
    if not frappe.get_meta("EC Cutting Line").has_field("auto_allocated"):
        raise RuntimeError("Reload EC Cutting Line: missing auto_allocated")
    for kind, name in (("Report", "EC COD Overview"), ("Workspace", "Ecommerce Management"),
                       ("Page", "ec-dashboard")):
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
    bundle_meta = frappe.get_meta("EC Product Bundle")
    for field in ("shopify_sku", "shopify_variant_id", "bundle_title",
                  "parent_item", "components"):
        if not bundle_meta.has_field(field):
            raise RuntimeError("Reload EC Product Bundle: missing " + field
                               + "; run bench migrate")
    if bundle_meta.get_field("parent_item").reqd:
        raise RuntimeError("EC Product Bundle parent_item must be optional "
                           "(recipes are keyed by Shopify SKU); run bench migrate")
    for field in ("parcel_review", "cutover_date", "cleared_cns",
                  "clearance_summary", "clearance_run_on"):
        if not frappe.get_meta("EC Booking Review").has_field(field):
            raise RuntimeError("Reload EC Booking Review: missing " + field
                               + "; run bench migrate")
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
            data = dict(doctype="EC Courier", courier_name=courier, enabled=1)
            if courier == "PostEx":
                # Voucher withholding defaults; verify against each payout voucher.
                data.update(calculate_tax=1, income_rate=2, sales_rate=2)
            frappe.get_doc(data).insert()
        # Existing couriers are never re-seeded: percentages are the
        # user's own configuration, and calculate_tax off with 0% + 0%
        # is a legitimate choice a migrate must not overwrite.
    if not frappe.db.get_single_value("EC Settings", "default_courier"):
        frappe.db.set_single_value("EC Settings", "default_courier", "PostEx")
