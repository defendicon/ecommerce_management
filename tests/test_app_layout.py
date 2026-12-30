from pathlib import Path
import unittest


class AppLayout(unittest.TestCase):
    def test_frappe_discovery(self):
        package = Path(__file__).resolve().parents[1] / "ecommerce_management"
        for name in ("hooks.py", "modules.txt", "patches.txt", "public/js/invoice.js", "public/js/ec_landing.js"):
            with self.subTest(name=name):
                self.assertTrue((package / name).is_file(), name)


class DashboardLanding(unittest.TestCase):
    def test_landing_redirect_is_scoped_to_ecommerce_workspace(self):
        package = Path(__file__).resolve().parents[1] / "ecommerce_management"
        hooks = (package / "hooks.py").read_text()
        self.assertIn("app_include_js", hooks)
        self.assertIn("/assets/ecommerce_management/js/ec_landing.js", hooks)
        js = (package / "public/js/ec_landing.js").read_text()
        # Exact workspace route only, dashboard roles only, Back-safe.
        self.assertIn('"ecommerce management"', js)
        self.assertIn("route.length !== 2", js)
        self.assertIn("replaceState", js)
        self.assertIn('frappe.set_route("ec-dashboard")', js)

    def test_dashboard_is_fluid_full_width(self):
        package = Path(__file__).resolve().parents[1] / "ecommerce_management"
        css = (package / "public/css/ecommerce_management.css").read_text()
        page = (package / "ecommerce_management/page/ec_dashboard/"
                "ec_dashboard.js").read_text()
        for text in (css, page):
            self.assertIn("max-width: 1600px", text.replace("max-width:1600px",
                                                           "max-width: 1600px"))
            self.assertNotIn("max-width: 1280px", text)
            self.assertNotIn("max-width:1280px", text)
