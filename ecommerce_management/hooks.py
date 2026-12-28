app_name = "ecommerce_management"
app_title = "Ecommerce Management"
app_publisher = "defendicon"
app_description = "Shopify and multi-courier COD review"
app_email = "135047084+defendicon@users.noreply.github.com"
app_license = "Proprietary"
required_apps = ["erpnext"]
before_install = "ecommerce_management.setup.preflight"
after_install = "ecommerce_management.setup.install"
after_migrate = "ecommerce_management.setup.install"
doctype_js = {"Sales Invoice": "public/js/invoice.js"}
scheduler_events = {"hourly": ["ecommerce_management.sync.poll"]}
doc_events = {
    "Sales Invoice": {
        "validate": "ecommerce_management.sync.validate_cn",
        "before_update_after_submit": "ecommerce_management.sync.validate_cn",
    },
    "Payment Entry": {"before_cancel": "ecommerce_management.settlement.guard_cancel"},
}
