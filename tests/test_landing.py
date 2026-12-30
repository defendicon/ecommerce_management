"""Landing redirect logic, exercised in Node with a fake desk."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

JS = (Path(__file__).resolve().parents[1] / "ecommerce_management"
      / "public/js/ec_landing.js")

HARNESS = """
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
function run(pathname, roles) {
    const replaced = [];
    const sandbox = {
        console, setTimeout: () => 0,
        location: {pathname, replace: url => replaced.push(url)},
        document: {documentElement: {style: {}},
                   addEventListener: () => {}},
        frappe: {user_roles: roles},
    };
    sandbox.window = sandbox;
    sandbox.window.addEventListener = () => {};
    vm.createContext(sandbox);
    vm.runInContext(code, sandbox);
    const api = sandbox.window.__ec_landing;
    return {replaced,
            route: api.route_from_pathname(pathname),
            workspace: api.is_workspace_route(api.route_from_pathname(pathname)),
            dashboard: api.is_dashboard_route(api.route_from_pathname(pathname))};
}
const cases = [
    ["/desk/ecommerce-management", ["System Manager"]],
    ["/desk/ec-dashboard", ["Accounts User"]],
    ["/desk/workspaces/ecommerce-management", ["Accounts Manager"]],
    ["/desk/ecommerce-management/ec-dashboard", ["System Manager"]],
    ["/desk/selling", ["System Manager"]],
    ["/desk/ecommerce-management/ec-shipment", ["System Manager"]],
    ["/desk/ecommerce-management", ["Sales User"]],
    ["/desk/ecommerce-management", []],
];
console.log(JSON.stringify(cases.map(([p, r]) => run(p, r))));
"""


@unittest.skipUnless(shutil.which("node"), "node required")
class LandingRedirect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(["node", "-e", HARNESS, str(JS)],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        cls.results = json.loads(out.stdout)

    def test_workspace_routes_redirect_on_first_load(self):
        for result in self.results[:3]:
            self.assertTrue(result["workspace"])
            self.assertEqual(
                result["replaced"],
                ["/desk/ecommerce-management/ec-dashboard"])

    def test_dashboard_and_other_routes_untouched(self):
        dashboard, selling, shipment = self.results[3:6]
        self.assertTrue(dashboard["dashboard"])
        for result in (dashboard, selling, shipment):
            self.assertEqual(result["replaced"], [])

    def test_no_dashboard_role_keeps_workspace(self):
        for result in self.results[6:]:
            self.assertTrue(result["workspace"])
            self.assertEqual(result["replaced"], [])


if __name__ == "__main__":
    unittest.main()
