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
        # Hard navigation: replaceState + set_route left the workspace
        # under the dashboard URL on first load until manual refresh.
        self.assertIn("location.replace", js)
        self.assertNotIn("history.replaceState", js)
        self.assertNotIn("frappe.set_route(", js)
        self.assertIn('"/ecommerce-management/ec-dashboard"', js)
        # Initial-load timing: pathname parsing plus polling, not only
        # a route-change listener that can miss the first render.
        self.assertIn("route_from_pathname(location.pathname)", js)
        self.assertIn("DOMContentLoaded", js)
        self.assertIn("frappe.ready", js)

    def test_dialog_styles_injected_by_js_with_dark_tagging(self):
        package = Path(__file__).resolve().parents[1] / "ecommerce_management"
        hooks = (package / "hooks.py").read_text()
        # Styles load before landing/dialogs via app_include_js.
        self.assertLess(hooks.index("ec_styles.js"),
                        hooks.index("ec_landing.js"))
        js = (package / "public/js/ec_styles.js").read_text()
        css = (package / "public/css/ecommerce_management.css").read_text()
        for selector in (".ec-summary", ".ec-table th", ".ec-tab",
                         ".ec-search", ".ec-badge-red", ".ec-kpi",
                         ".ec-ui.ec-dark"):
            self.assertIn(selector, js)
            self.assertIn(selector, css)
        for marker in ("ec-ui-styles", "ec-dark", "data-theme-mode",
                       "prefers-color-scheme", "MutationObserver",
                       "localStorage"):
            self.assertIn(marker, js)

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
