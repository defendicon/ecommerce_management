/* Ecommerce Management landing: opening the app goes straight to the
 * dashboard instead of the workspace shortcut grid.
 *
 * Why a hard navigation: on first load the SPA router renders the
 * workspace before app_include_js listeners see a route change, and
 * replaceState + frappe.set_route left the workspace content sitting
 * under the dashboard URL until a manual refresh. A location.replace
 * to the module-prefixed dashboard URL renders the dashboard exactly
 * like that refresh did, and replace keeps Back sane (no workspace ->
 * dashboard bounce). Only the Ecommerce Management workspace route
 * (and the short /desk/ec-dashboard form, which renders the workspace
 * in Frappe v16) redirects; every other workspace, list, form and
 * report is untouched. Users without a dashboard role keep the
 * workspace. */
(function () {
    if (window.__ec_landing_bound) return;
    window.__ec_landing_bound = true;

    const DASHBOARD_ROLES = ["Accounts Manager", "Accounts User",
                             "System Manager"];
    const DASHBOARD_PATH = "/ecommerce-management/ec-dashboard";
    let redirecting = false;
    let polls = 0;

    function route_from_pathname(pathname) {
        const parts = String(pathname || "").split("/")
            .filter(Boolean)
            .map(part => {
                try { return decodeURIComponent(part).toLowerCase(); }
                catch (error) { return part.toLowerCase(); }
            });
        const desk = parts.indexOf("desk");
        return desk >= 0 ? parts.slice(desk + 1) : parts;
    }

    function is_workspace_route(route) {
        if (!route || !route.length) return false;
        if (route.length === 1) {
            return route[0] === "ecommerce-management" ||
                   route[0] === "ec-dashboard";
        }
        if (route.length === 2) {
            return (route[0] === "workspaces" || route[0] === "workspace") &&
                   (route[1] === "ecommerce-management" ||
                    route[1] === "ecommerce management");
        }
        return false;
    }

    function is_dashboard_route(route) {
        return route && route.length === 2 &&
               route[0] === "ecommerce-management" &&
               route[1] === "ec-dashboard";
    }

    function has_dashboard_role() {
        const roles = (window.frappe && frappe.user_roles) || [];
        return roles.some(role => DASHBOARD_ROLES.includes(role));
    }

    function desk_base() {
        const desk = location.pathname.indexOf("/desk");
        return desk >= 0 ? location.pathname.slice(0, desk + 5) : "/desk";
    }

    function go_dashboard() {
        if (redirecting) return;
        redirecting = true;
        /* Hide the workspace flash while the dashboard loads. */
        try {
            document.documentElement.style.visibility = "hidden";
        } catch (error) { /* navigation still proceeds */ }
        location.replace(desk_base() + DASHBOARD_PATH);
    }

    function maybe_redirect() {
        try {
            if (redirecting) return true;
            const route = route_from_pathname(location.pathname);
            if (is_dashboard_route(route)) return true;
            if (!is_workspace_route(route)) return true;
            if (!has_dashboard_role()) return false;
            go_dashboard();
            return true;
        } catch (error) {
            return false;
        }
    }

    /* First load: app_include_js can run before frappe.user_roles is
       populated and after the router already rendered the workspace,
       so poll briefly instead of trusting a single route-change. */
    function poll() {
        if (maybe_redirect()) return;
        if (++polls < 40) setTimeout(poll, 250);
    }

    function event_poll() { polls = 0; poll(); }
    if (window.frappe && frappe.router && frappe.router.on) {
        frappe.router.on("change", event_poll);
    }
    if (window.jQuery) {
        $(document).on("page-change", event_poll);
        $(document).ready(event_poll);
    }
    if (window.frappe && frappe.ready) frappe.ready(event_poll);
    document.addEventListener("DOMContentLoaded", event_poll);
    window.addEventListener("load", event_poll);
    window.addEventListener("popstate", event_poll);
    poll();

    /* Exposed for unit tests. */
    window.__ec_landing = {route_from_pathname, is_workspace_route,
                           is_dashboard_route, maybe_redirect};
})();
