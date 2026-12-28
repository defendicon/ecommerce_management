import frappe
from frappe.model.document import Document
from ecommerce_management.settlement import calculate, post


class ECSettlement(Document):
    def validate(self):
        self.payment_entry = None
        if self.docstatus == 0:
            calculate(self)

    def on_submit(self):
        post(self)

    def on_cancel(self):
        entry = frappe.get_doc("Payment Entry", self.payment_entry, for_update=True)
        entry.cancel()
