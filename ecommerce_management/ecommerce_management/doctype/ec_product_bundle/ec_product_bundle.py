import frappe
from frappe.model.document import Document

from ecommerce_management.bundles import validate_recipe


class ECProductBundle(Document):
    def validate(self):
        nested = []
        for row in self.components or []:
            if not row.item:
                continue
            if frappe.db.get_value("Item", row.item, "disabled"):
                frappe.throw(f"Component {row.item} is a disabled Item.")
            other = frappe.db.get_value(
                "EC Product Bundle",
                {"parent_item": row.item, "enabled": 1, "name": ["!=", self.name or ""]},
                "name")
            if other:
                nested.append(row.item)
        try:
            validate_recipe(self.parent_item, self.components, nested)
        except ValueError as error:
            frappe.throw(str(error))
