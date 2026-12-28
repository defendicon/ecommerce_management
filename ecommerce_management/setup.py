def install():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    fields = []
    previous = "customer"
    for key, label, kind in [
        ("order", "Shopify Order ID", "Data"),
        ("buyer", "Online Buyer", "Data"),
        ("phone", "Online Phone", "Data"),
        ("cn", "PostEx Tracking Number", "Data"),
        ("fee", "Booking Charges (PKR)", "Currency"),
        ("terms", "Booking Terms", "Select"),
    ]:
        name = "custom_ec_" + key
        field = dict(fieldname=name, label=label, fieldtype=kind, insert_after=previous,
                     no_copy=1, in_standard_filter=int(kind == "Data"))
        if key == "terms":
            field["options"] = "\nCredit\nPaid at booking"
        if key == "cn":
            field["allow_on_submit"] = 1
        fields.append(field)
        previous = name
    create_custom_fields({"Sales Invoice": fields}, update=True)
