app_name = "ecommerce_management"
app_title = "Ecommerce Management"
app_publisher = "defendicon"
app_description = "Shopify orders, dispatch and multi-courier COD payout for ERPNext"
app_email = "135047084+defendicon@users.noreply.github.com"
app_license = "Proprietary"
required_apps = ["erpnext"]
before_install = "ecommerce_management.setup.preflight"
after_install = "ecommerce_management.setup.install"
after_migrate = "ecommerce_management.setup.install"
doctype_js = {"Sales Invoice": "public/js/invoice.js",
              "Sales Order": "public/js/sales_order.js",
              "Item": "public/js/item_bundle.js"}
doctype_list_js = {"Sales Order": "public/js/shopify_orders.js",
                   "Item": "public/js/shopify_products.js"}
scheduler_events = {"hourly": ["ecommerce_management.sync.poll"]}
doc_events = {
    "Sales Invoice": {
        "validate": "ecommerce_management.sync.validate_cn",
        "before_update_after_submit": "ecommerce_management.sync.validate_cn",
    },
    "Payment Entry": {"before_cancel": "ecommerce_management.settlement.guard_cancel"},
}
