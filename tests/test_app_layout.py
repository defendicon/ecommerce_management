from pathlib import Path
import unittest


class AppLayout(unittest.TestCase):
    def test_frappe_discovery(self):
        package = Path(__file__).resolve().parents[1] / "ecommerce_management"
        for name in ("hooks.py", "modules.txt", "patches.txt", "public/js/invoice.js"):
            with self.subTest(name=name):
                self.assertTrue((package / name).is_file(), name)
