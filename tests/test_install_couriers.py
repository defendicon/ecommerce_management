import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock

from ecommerce_management.setup import seed_couriers


class InstallCouriers(TestCase):
    def test_no_early_link_defaults_on_settings(self):
        folder = Path(__file__).parents[1] / "ecommerce_management/ecommerce_management/doctype/ec_settings"
        settings = json.loads((folder / "ec_settings.json").read_text())
        field = next(f for f in settings["fields"] if f["fieldname"] == "default_courier")
        self.assertEqual(field["options"], "EC Courier")
        self.assertTrue(field["reqd"])
        self.assertFalse(field.get("default"))

    def test_seed_then_link_and_retry(self):
        frappe = MagicMock()
        couriers = {}
        defaults = {}
        frappe.db.exists.side_effect = lambda dt, name: name in couriers

        def insert(data):
            name = data["courier_name"]
            self.assertNotIn(name, couriers)
            couriers[name] = data["enabled"]

        def link(dt, field, value):
            self.assertIn(value, couriers)
            defaults[field] = value

        frappe.get_doc.side_effect = lambda data: SimpleNamespace(insert=lambda: insert(data))
        frappe.db.get_single_value.side_effect = lambda dt, key: defaults.get(key)
        frappe.db.set_single_value.side_effect = link
        seed_couriers(frappe)
        self.assertEqual(defaults["default_courier"], "PostEx")
        self.assertEqual(couriers, {"PostEx": 1, "TCS": 1})
        defaults["default_courier"] = "TCS"
        couriers["PostEx"] = 0
        seed_couriers(frappe)
        self.assertEqual(defaults["default_courier"], "TCS")
        self.assertEqual(couriers["PostEx"], 0)
        frappe.db.set_single_value.assert_called_once()
        # A migrate never overwrites an existing courier's withholding
        # percentages, even calculate_tax off with 0% + 0%.
        frappe.db.set_value.assert_not_called()
