/* Ecommerce Management landing: opening the app goes straight to the
 * dashboard instead of the workspace shortcut grid.
 *
 * Only the exact Ecommerce Management workspace route redirects; every
 * other workspace, list, form and report is untouched. The current
 * history entry is replaced before navigating, so Back does not bounce
 * workspace -> dashboard in a loop. Users without a dashboard role keep
 * the workspace. The workspace itself still exists (shortcuts, sidebar)
 * and every shortcut is also a quick action on the dashboard. */
(function () {
    if (window.__ec_landing_bound) return;
    window.__ec_landing_bound = true;

    const WORKSPACE_ROUTES = [
        ["workspaces", "ecommerce management"],
        ["workspace", "ecommerce-management"],
        ["workspaces", "ecommerce-management"],
    ];
    const DASHBOARD_ROLES = ["Accounts Manager", "Accounts User",
                             "System Manager"];
    let redirecting = false;

    function is_ecommerce_workspace(route) {
        if (!route) return false;
        const normalized = route.map(part => String(part).toLowerCase());
        /* The short page route alone (/desk/ec-dashboard) renders the
           workspace in Frappe v16; the working route is module-prefixed
           (/desk/ecommerce-management/ec-dashboard), so redirect that
           form too. */
        if (normalized.length === 1 && normalized[0] === "ec-dashboard")
            return true;
        if (normalized.length !== 2) return false;
        return WORKSPACE_ROUTES.some(
            known => known[0] === normalized[0] &&
                     known[1] === normalized[1]);
    }

    function maybe_redirect() {
        try {
            if (redirecting || !window.frappe || !frappe.get_route) return;
            if (!is_ecommerce_workspace(frappe.get_route())) return;
            const roles = frappe.user_roles || [];
            if (!roles.some(role => DASHBOARD_ROLES.includes(role))) return;
            redirecting = true;
            if (window.history && history.replaceState) {
                const desk = location.pathname.indexOf("/desk");
                const base = desk >= 0
                    ? location.pathname.slice(0, desk + 5) : "/desk";
                history.replaceState(
                    null, "",
                    base + "/ecommerce-management/ec-dashboard");
            }
            frappe.set_route("ecommerce-management", "ec-dashboard");
            setTimeout(() => { redirecting = false; }, 1000);
        } catch (error) {
            redirecting = false;
        }
    }

    if (window.frappe && frappe.router && frappe.router.on) {
        frappe.router.on("change", maybe_redirect);
    }
    if (window.jQuery) {
        $(document).on("page-change", maybe_redirect);
        $(document).ready(maybe_redirect);
    }
    maybe_redirect();
})();
