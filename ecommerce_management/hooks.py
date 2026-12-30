app_name = "ecommerce_management"
app_title = "Ecommerce Management"
app_publisher = "defendicon"
app_description = "Shopify orders, dispatch and multi-courier COD payout for ERPNext"
app_email = "135047084+defendicon@users.noreply.github.com"
app_license = "Proprietary"
required_apps = ["erpnext"]
# One design language for every custom screen (dialogs, booking review,
# badges, tabs, tables); scoped to .ec-ui / ec- classes, theme-aware.
app_include_css = ["/assets/ecommerce_management/css/ecommerce_management.css"]
# ec_styles first: injects the full ec-ui stylesheet + dark tagging so
# dialogs render correctly even if the CSS bundle above is stale.
# Opening the app lands on the dashboard, not the workspace shortcuts.
app_include_js = ["/assets/ecommerce_management/js/ec_styles.js",
                  "/assets/ecommerce_management/js/ec_landing.js"]
before_install = "ecommerce_management.setup.preflight"
after_install = "ecommerce_management.setup.install"
after_migrate = "ecommerce_management.setup.install"
doctype_js = {"Sales Invoice": "public/js/invoice.js",
              "Sales Order": "public/js/sales_order.js",
              "Item": "public/js/item_bundle.js"}
doctype_list_js = {"Sales Order": "public/js/shopify_orders.js",
                   "Item": "public/js/shopify_products.js"}
scheduler_events = {"hourly": ["ecommerce_management.sync.poll"]}
# Cancelling/trashing a dispatched document deletes its unsettled
# EC Shipment (settled/final shipments block with a clear message), so
# cancelled invoices/delivery notes/orders can actually be deleted.
_CANCEL_CASCADE = {
    "before_cancel": "ecommerce_management.dispatch.cancel_linked_shipments",
    "on_cancel": "ecommerce_management.dispatch.cancel_linked_shipments",
    "on_trash": "ecommerce_management.dispatch.cancel_linked_shipments",
}
doc_events = {
    "Sales Order": dict(_CANCEL_CASCADE),
    "Delivery Note": dict(_CANCEL_CASCADE),
    "Sales Invoice": {
        "validate": "ecommerce_management.sync.validate_cn",
        "before_update_after_submit": "ecommerce_management.sync.validate_cn",
        **_CANCEL_CASCADE,
    },
    "Payment Entry": {"before_cancel": "ecommerce_management.settlement.guard_cancel"},
}
