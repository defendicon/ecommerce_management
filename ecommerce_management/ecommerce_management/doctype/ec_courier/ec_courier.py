import frappe
from frappe.model.document import Document

from ecommerce_management.accounts import DEDUCTIONS, RECEIPT, check_ledger
from ecommerce_management.settlement import validate_rate


class ECCourier(Document):
    def validate(self):
        if self.courier_name != self.name:
            frappe.throw("Courier names are permanent. Disable new bookings instead.")
        validate_rate(self.get("income_rate"), "Withholding Income Tax Rate")
        validate_rate(self.get("sales_rate"), "Withholding Sales Tax Rate")
        for key in (RECEIPT, *DEDUCTIONS):
            if self.get(key):
                ledger = frappe.get_doc("Account", self.get(key))
                ledger.check_permission("read")
                try:
                    check_ledger(key, ledger, frappe.get_single("EC Settings").company)
                except ValueError as error:
                    frappe.throw(str(error))
