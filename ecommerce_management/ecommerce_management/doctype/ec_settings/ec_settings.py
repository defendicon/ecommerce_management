import frappe
from frappe.model.document import Document

from ecommerce_management.accounts import validate_settings


class ECSettings(Document):
    def validate(self):
        try:
            validate_settings(self, frappe.get_doc)
        except ValueError as error:
            frappe.throw(str(error))
