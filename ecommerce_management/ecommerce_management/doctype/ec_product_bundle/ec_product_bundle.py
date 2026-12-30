import frappe
from frappe.model.document import Document

from ecommerce_management.bundles import validate_recipe


class ECProductBundle(Document):
    def autoname(self):
        # New recipes are named by their Shopify combo SKU. The legacy
        # parent-item fallback keeps old-style recipes nameable; documents
        # created before this change keep their existing names untouched.
        self._default_sku()
        self.name = self.shopify_sku

    def _default_sku(self):
        self.shopify_sku = (self.shopify_sku or "").strip() or self.parent_item
        self.shopify_variant_id = (str(self.shopify_variant_id).strip()
                                   if self.shopify_variant_id else None)

    def validate(self):
        self._default_sku()
        if self.shopify_sku:
            other = frappe.db.get_value(
                "EC Product Bundle",
                {"shopify_sku": self.shopify_sku,
                 "name": ["!=", self.name or ""]},
                "name")
            if other:
                frappe.throw(f"A bundle recipe already exists for Shopify "
                             f"SKU {self.shopify_sku} ({other}). Edit that "
                             "recipe instead of creating another one.")
        if self.shopify_variant_id:
            other = frappe.db.get_value(
                "EC Product Bundle",
                {"shopify_variant_id": self.shopify_variant_id,
                 "name": ["!=", self.name or ""]},
                "name")
            if other:
                frappe.throw(f"A bundle recipe already exists for Shopify "
                             f"variant {self.shopify_variant_id} ({other}).")
        nested = []
        for row in self.components or []:
            if not row.item:
                continue
            if frappe.db.get_value("Item", row.item, "disabled"):
                frappe.throw(f"Component {row.item} is a disabled Item.")
            # Nested: the component item code is itself a combo SKU (or a
            # legacy combo item) with its own enabled recipe.
            for field in ("shopify_sku", "parent_item"):
                other = frappe.db.get_value(
                    "EC Product Bundle",
                    {field: row.item, "enabled": 1,
                     "name": ["!=", self.name or ""]},
                    "name")
                if other:
                    nested.append(row.item)
                    break
        try:
            validate_recipe(self.shopify_sku, self.components, nested)
        except ValueError as error:
            frappe.throw(str(error))
