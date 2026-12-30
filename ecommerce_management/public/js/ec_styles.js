/* Ecommerce Management shared styles, injected by JS.
 *
 * Why: the external app_include_css bundle can be stale on a bench
 * (old asset served after update), which left dialogs with white
 * summary boxes / table headers in dark theme while JS was current.
 * This file is loaded via app_include_js before any dialog opens and
 * injects the full ec-ui stylesheet idempotently, so dialogs render
 * correctly even if the CSS bundle is absent or stale. The external
 * CSS file remains for completeness; keep the two in sync (a test
 * asserts key selectors exist in both).
 *
 * Dark detection is deliberately redundant: theme attributes/classes,
 * Frappe theme API, stored theme, then system preference. Every
 * .ec-ui container is tagged .ec-dark/.ec-light and kept tagged as
 * dialogs are added to the DOM. */
(function () {
    if (window.__ec_styles_bound) return;
    window.__ec_styles_bound = true;

    const CSS = "/*\n * Ecommerce Management \u2014 one design language for every custom screen.\n *\n * Scope rule: everything lives under .ec-ui (dialog bodies, the booking\n * review panel) or an ec- prefixed component class, so native Frappe\n * forms keep their own styling. Colours come from Frappe theme variables\n * so light/dark mode both work; fallbacks match the light theme.\n *\n * Shared vocabulary used by every screen:\n *   .ec-summary      one-line tinted summary box (+ optional details)\n *   .ec-tabs/.ec-tab filter pills with .ec-count numbers\n *   .ec-toolbar      grouped action bar (.ec-group, .ec-selected-count)\n *   .ec-table-wrap   scrolling frame; .ec-table sticky header, zebra, hover\n *   .ec-badge-*      status pills: green done, blue bundle/info,\n *                    amber need action, red problem, grey neutral\n *   .ec-search       prominent search input with icon\n *   .ec-cards/.ec-card  totals and summary figures\n *   .ec-empty        empty state\n */\n\n\n/* Colour tokens: light mode follows Frappe variables with fallbacks;\n   dark mode uses explicit values because some themes (and custom desk\n   themes) leave --card-bg / --control-bg light while text turns light,\n   which produced white summary boxes with unreadable text. */\n.ec-ui, .ec-search-panel {\n    --ec-surface: var(--card-bg, #ffffff);\n    --ec-surface-2: var(--control-bg, #f4f5f6);\n    --ec-text: var(--text-color, #1f272e);\n    --ec-muted: var(--text-muted, #6c757d);\n    --ec-border: var(--border-color, #e2e6e9);\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui,\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-search-panel,\n.ec-ui[data-theme-mode=\"dark\"] {\n    --ec-surface: #232323;\n    --ec-surface-2: #2b2b2b;\n    --ec-text: #f5f5f5;\n    --ec-muted: #bdbdbd;\n    --ec-border: #3f3f3f;\n    color: var(--ec-text);\n}\n/* Explicit dark surfaces for every component, belt and braces: even if a\n   token above is overridden by the theme, these stay dark with light text. */\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui :is(\n    .ec-summary, .ec-table-wrap, .ec-table th, .ec-tab, .ec-kpi,\n    .ec-panel, .ec-search input, .ec-search-panel, input, select, textarea) {\n    background-color: #232323;\n    color: #f5f5f5;\n    border-color: #3f3f3f;\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui :is(\n    .ec-summary, .ec-table th) { background-color: #2b2b2b; }\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui .ec-table td {\n    color: #f5f5f5; border-color: #3f3f3f;\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui .ec-tab.active {\n    background-color: var(--primary, #2490ef); color: #ffffff;\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui\n    :is(.btn-default, .btn:not(.btn-primary)) {\n    background-color: #2b2b2b; color: #f5f5f5; border-color: #3f3f3f;\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-ui :is(\n    .ec-muted, .ec-note, .ec-kpi-label, .ec-kpi-sub, .ec-section-title,\n    .ec-chart-label, .ec-chart-money, .ec-empty, .ec-selected-count) {\n    color: #bdbdbd;\n}\n\n.ec-ui {\n    font-size: 13px;\n    color: var(--ec-text);\n    min-width: 0;\n}\n.ec-ui p { margin: 0 0 8px; }\n.ec-title { font-weight: 600; }\n.ec-muted { color: var(--ec-muted); font-size: 12px; margin-top: 2px; }\n.ec-note { color: var(--ec-muted); font-size: 12px; margin-top: 4px; }\n.ec-money { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }\n.ec-section-title {\n    font-size: 11px; font-weight: 700; text-transform: uppercase;\n    letter-spacing: .05em; color: var(--ec-muted);\n    margin: 14px 0 8px;\n}\n\n/* Summary / intro box */\n.ec-summary {\n    display: flex; gap: 12px; align-items: flex-start;\n    justify-content: space-between;\n    background: var(--ec-surface-2);\n    border: 1px solid var(--ec-border);\n    border-radius: 8px; padding: 10px 12px; margin-bottom: 10px;\n}\n.ec-summary p { margin: 0; }\n.ec-summary details { white-space: nowrap; }\n.ec-summary details p {\n    white-space: normal; max-width: 560px; margin-top: 6px;\n    color: var(--ec-muted);\n}\n.ec-summary summary { cursor: pointer; color: var(--primary); font-weight: 600; }\n\n/* Filter tabs / pills with counts */\n.ec-tabs { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-bottom: 8px; }\n.ec-tab {\n    border: 1px solid var(--ec-border);\n    background: var(--ec-surface); color: var(--ec-text);\n    border-radius: 999px; padding: 4px 12px; cursor: pointer;\n    font-size: 12px; line-height: 1.5;\n}\n.ec-tab:hover { border-color: var(--primary); }\n.ec-tab.active {\n    background: var(--primary); border-color: var(--primary);\n    color: var(--white); font-weight: 600;\n}\n.ec-tab .ec-count { opacity: .75; margin-left: 4px; font-variant-numeric: tabular-nums; }\n.ec-tabs .ec-tabs-end { margin-left: auto; }\n\n/* Toolbar with grouped actions */\n.ec-toolbar {\n    display: flex; gap: 14px; flex-wrap: wrap; align-items: center;\n    border-top: 1px solid var(--ec-border);\n    border-bottom: 1px solid var(--ec-border);\n    padding: 8px 0; margin-bottom: 8px;\n}\n.ec-group { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }\n.ec-group + .ec-group {\n    border-left: 1px solid var(--ec-border); padding-left: 14px;\n}\n.ec-selected-count {\n    margin-left: auto; white-space: nowrap;\n    color: var(--ec-muted); font-size: 12px;\n}\n\n/* Tables */\n.ec-table-wrap {\n    max-height: 52vh; overflow: auto;\n    border: 1px solid var(--ec-border); border-radius: 8px;\n    background: var(--ec-surface);\n}\n.ec-table {\n    margin: 0; width: 100%; border-collapse: separate; border-spacing: 0;\n    font-size: 13px;\n}\n.ec-table th {\n    position: sticky; top: 0; z-index: 2;\n    background: var(--ec-surface-2);\n    text-align: left; font-size: 11px; text-transform: uppercase;\n    letter-spacing: .04em; color: var(--ec-muted);\n    padding: 8px 10px; border-bottom: 1px solid var(--ec-border);\n    white-space: nowrap;\n}\n.ec-table td {\n    padding: 8px 10px; vertical-align: top;\n    border-bottom: 1px solid var(--ec-border);\n    overflow-wrap: anywhere;\n}\n.ec-table tbody tr:nth-child(even) { background: rgba(127, 127, 127, .045); }\n.ec-table tbody tr:hover { background: rgba(36, 144, 239, .06); }\n.ec-table .ec-money { text-align: right; }\n.ec-table-wide { min-width: 980px; }\n.ec-sku { width: 180px; }\n.ec-table button { max-width: 100%; white-space: normal; height: auto; }\n\n/* Status badges \u2014 same wording/colour meaning on every screen */\n.ec-badge {\n    display: inline-block; padding: 2px 9px; border-radius: 999px;\n    font-size: 11px; font-weight: 600; line-height: 1.6; white-space: nowrap;\n}\n.ec-badge-green { background: rgba(40, 167, 69, .14); color: #1e7e34; }\n.ec-badge-blue { background: rgba(36, 144, 239, .14); color: #1565c0; }\n.ec-badge-amber { background: rgba(255, 152, 0, .16); color: #9c5c00; }\n.ec-badge-red { background: rgba(220, 53, 69, .13); color: #b02a37; }\n.ec-badge-grey { background: rgba(127, 127, 127, .16); color: var(--ec-muted); }\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-badge-green { color: #6fdc8c; }\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-badge-blue { color: #7ab8f5; }\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-badge-amber { color: #ffbe55; }\n:is([data-theme-mode=\"dark\"], html.dark, body.dark) .ec-badge-red { color: #ff8585; }\n\n/* Prominent search input (link-existing-item, parcel search, order search) */\n.ec-search { position: relative; min-width: 240px; margin-bottom: 8px; }\n.ec-search svg {\n    position: absolute; left: 8px; top: 50%; transform: translateY(-50%);\n    width: 14px; height: 14px; color: var(--ec-muted);\n    pointer-events: none;\n}\n.ec-search input {\n    width: 100%; padding-left: 28px;\n    border: 1.5px solid var(--primary); border-radius: 6px;\n    background: var(--ec-surface); color: var(--ec-text);\n}\n.ec-search-inline { margin-bottom: 0; min-width: 260px; }\n\n/* Item-search dropdown panel (appended to body, fixed position) */\n.ec-search-panel {\n    position: fixed; z-index: 2000; display: none;\n    background: var(--ec-surface); color: var(--ec-text);\n    border: 1px solid var(--ec-border); border-radius: 6px;\n    box-shadow: 0 6px 18px rgba(0, 0, 0, .18);\n    max-height: 260px; overflow: auto; font-size: 13px;\n}\n.ec-search-panel .ec-search-row { padding: 7px 10px; cursor: pointer; }\n.ec-search-panel .ec-search-row.highlighted { background: var(--ec-surface-2); }\n.ec-search-panel .ec-search-state { padding: 8px 10px; color: var(--ec-muted); }\n\n/* Totals / summary cards */\n.ec-cards { display: flex; gap: 16px; flex-wrap: wrap; }\n.ec-card { flex: 1 1 300px; min-width: 0; }\n.ec-card .ec-table { min-width: 0; }\n.ec-card .ec-table td:last-child { text-align: right; font-variant-numeric: tabular-nums; }\n\n/* Empty state + pager */\n.ec-empty { padding: 28px; text-align: center; color: var(--ec-muted); }\n.ec-pager { display: flex; gap: 6px; align-items: center; margin-top: 8px; font-size: 12px; }\n.ec-pager .ec-pager-count { color: var(--ec-muted); }\n\n/* Booking-review parcel table keeps its card layout on narrow screens */\n.ec-parcels { container-type: inline-size; min-width: 0; max-width: 100%; }\n.ec-parcels .ec-parcel-table { table-layout: fixed; }\n.ec-parcels .ec-parcel-table :is(th, td) { padding: 8px 6px; }\n@container (max-width: 820px) {\n    .ec-parcels .ec-parcel-table, .ec-parcels .ec-parcel-table tbody { display: block; }\n    .ec-parcels .ec-parcel-table thead { display: none; }\n    .ec-parcels .ec-parcel-table tr {\n        display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));\n        border: 1px solid var(--ec-border);\n        margin-bottom: 8px; border-radius: 8px;\n    }\n    .ec-parcels .ec-parcel-table td { display: block; border: 0; min-width: 0; }\n    .ec-parcels .ec-parcel-table td:before {\n        content: attr(data-label); display: block; font-weight: 600;\n        font-size: 11px; text-transform: uppercase; letter-spacing: .04em;\n        color: var(--ec-muted); margin-bottom: 3px;\n    }\n}\n@container (max-width: 560px) {\n    .ec-parcels .ec-parcel-table tr { grid-template-columns: repeat(2, minmax(0, 1fr)); }\n}\n\n@media (max-width: 900px) {\n    .ec-summary { flex-direction: column; }\n    .ec-group + .ec-group { border-left: none; padding-left: 0; }\n    .ec-selected-count { margin-left: 0; }\n}\n\n/* Dashboard landing page (ec-dashboard): fluid full width, capped and\n   centred only on very wide screens so there is no empty right third. */\n.ec-dashboard { width: 100%; max-width: 1600px; margin-inline: auto;\n    box-sizing: border-box; }\n.ec-dashboard * { box-sizing: border-box; }\n.ec-dashboard-page .layout-main-section-wrapper,\n.ec-dashboard-page .layout-main-section { max-width: none; width: 100%; }\n.ec-kpis {\n    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));\n    gap: 12px; margin-bottom: 12px;\n}\n.ec-kpi {\n    display: flex; flex-direction: column; align-items: flex-start; gap: 2px;\n    text-align: left; cursor: pointer;\n    background: var(--ec-surface); color: var(--ec-text);\n    border: 1px solid var(--ec-border); border-radius: 10px;\n    padding: 14px 16px;\n}\n.ec-kpi:hover { border-color: var(--primary); }\n.ec-kpi-label {\n    font-size: 11px; font-weight: 700; text-transform: uppercase;\n    letter-spacing: .05em; color: var(--ec-muted);\n}\n.ec-kpi-value { font-size: 24px; font-weight: 700; line-height: 1.25;\n    font-variant-numeric: tabular-nums; }\n.ec-kpi-sub { font-size: 12px; color: var(--ec-muted); }\n.ec-panels {\n    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));\n    gap: 12px; margin-bottom: 12px;\n}\n.ec-panel {\n    background: var(--ec-surface); color: var(--ec-text);\n    border: 1px solid var(--ec-border); border-radius: 10px;\n    padding: 6px 16px 16px; min-width: 0;\n}\n.ec-panel-wide { grid-column: 1 / -1; }\n.ec-panel .ec-table-wrap { max-height: none; }\n.ec-chart {\n    display: grid; grid-template-columns: repeat(8, minmax(0, 1fr));\n    gap: 8px; align-items: end; margin-top: 8px;\n}\n.ec-chart-week { text-align: center; min-width: 0; }\n.ec-chart-bars {\n    display: flex; align-items: flex-end; justify-content: center;\n    gap: 3px; height: 120px;\n    border-bottom: 1px solid var(--ec-border);\n}\n.ec-bar { width: clamp(10px, 2vw, 28px); min-height: 2px; border-radius: 3px 3px 0 0; }\n.ec-bar-delivered { background: var(--primary); }\n.ec-bar-returns { background: rgba(220, 53, 69, .75); }\n.ec-chart-count { font-weight: 600; margin-top: 6px;\n    font-variant-numeric: tabular-nums; }\n.ec-chart-label { color: var(--ec-muted); font-size: 11px; }\n.ec-chart-money { color: var(--ec-muted); font-size: 11px;\n    font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }\n.ec-chart-legend { margin-top: 10px; }\n@media (max-width: 900px) {\n    .ec-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }\n    .ec-panels { grid-template-columns: minmax(0, 1fr); }\n    .ec-kpi-value { font-size: 20px; }\n}\n@media (max-width: 560px) {\n    .ec-kpis { grid-template-columns: minmax(0, 1fr); }\n    .ec-bar { width: 10px; }\n}\n\n/* Dialog shell in dark mode: if the theme leaves the modal white while\n   text turns light, force the whole dialog dark when it holds ec-ui. */\n:is([data-theme-mode=\"dark\"], html.dark, body.dark)\n    .modal-content:has(.ec-ui),\n:is([data-theme-mode=\"dark\"], html.dark, body.dark)\n    .modal-content:has(.ec-ui) :is(.modal-header, .modal-body, .modal-footer) {\n    background-color: #1c1c1c;\n    color: #f5f5f5;\n    border-color: #3f3f3f;\n}\n:is([data-theme-mode=\"dark\"], html.dark, body.dark)\n    .modal-content:has(.ec-ui) :is(.modal-title, label, .control-label) {\n    color: #f5f5f5;\n}\n\n/* Pre-cutover Shopify orders: muted rows, explicit warning */\n.ec-table tr.ec-row-old td { opacity: .62; }\n.ec-warning {\n    background: rgba(255, 152, 0, .14); color: var(--ec-text);\n    border: 1px solid rgba(255, 152, 0, .55); border-radius: 8px;\n    padding: 10px 12px; margin-bottom: 10px;\n}\n\n/* JS-tagged dark scope: ec_styles.js detects dark mode robustly (theme\n   attributes/classes, stored theme, system preference) and tags every\n   .ec-ui container with .ec-dark, so these rules apply even when the\n   desk theme exposes no dark attribute/class the selectors above match. */\n.ec-ui.ec-dark, .ec-search-panel.ec-dark {\n    --ec-surface: #232323; --ec-surface-2: #2b2b2b;\n    --ec-text: #f5f5f5; --ec-muted: #bdbdbd; --ec-border: #3f3f3f;\n    color: #f5f5f5;\n}\n.ec-ui.ec-dark :is(.ec-summary, .ec-table-wrap, .ec-table th, .ec-tab,\n    .ec-kpi, .ec-panel, .ec-search input, .ec-search-panel,\n    input, select, textarea) {\n    background-color: #232323; color: #f5f5f5; border-color: #3f3f3f;\n}\n.ec-ui.ec-dark :is(.ec-summary, .ec-table th) { background-color: #2b2b2b; }\n.ec-ui.ec-dark .ec-table td { color: #f5f5f5; border-color: #3f3f3f; }\n.ec-ui.ec-dark .ec-tab.active {\n    background-color: var(--primary, #2490ef); color: #ffffff;\n}\n.ec-ui.ec-dark :is(.btn-default, .btn:not(.btn-primary)) {\n    background-color: #2b2b2b; color: #f5f5f5; border-color: #3f3f3f;\n}\n.ec-ui.ec-dark :is(.ec-muted, .ec-note, .ec-kpi-label, .ec-kpi-sub,\n    .ec-section-title, .ec-chart-label, .ec-chart-money, .ec-empty,\n    .ec-selected-count) { color: #bdbdbd; }\n.ec-ui.ec-dark .ec-badge-green { color: #6fdc8c; }\n.ec-ui.ec-dark .ec-badge-blue { color: #7ab8f5; }\n.ec-ui.ec-dark .ec-badge-amber { color: #ffbe55; }\n.ec-ui.ec-dark .ec-badge-red { color: #ff8585; }\n.modal-content:has(.ec-ui.ec-dark),\n.modal-content:has(.ec-ui.ec-dark)\n    :is(.modal-header, .modal-body, .modal-footer) {\n    background-color: #1c1c1c; color: #f5f5f5; border-color: #3f3f3f;\n}\n.modal-content:has(.ec-ui.ec-dark) :is(.modal-title, label, .control-label) {\n    color: #f5f5f5;\n}\n";

    function inject() {
        if (document.getElementById("ec-ui-styles")) return;
        const style = document.createElement("style");
        style.id = "ec-ui-styles";
        style.textContent = CSS;
        (document.head || document.documentElement).appendChild(style);
    }

    function stored_theme() {
        try {
            const keys = ["theme", "frappe-theme", "desk-theme",
                          "color-scheme"];
            for (const key of keys) {
                const value = (localStorage.getItem(key) || "")
                    .toLowerCase();
                if (value.includes("dark")) return "dark";
                if (value.includes("light")) return "light";
                if (value.includes("auto") || value.includes("system"))
                    return "auto";
            }
        } catch (error) { /* storage unavailable */ }
        return "";
    }

    function is_dark() {
        const html = document.documentElement;
        const body = document.body;
        const attr = (html.getAttribute("data-theme-mode") ||
                      (body && body.getAttribute("data-theme-mode")) ||
                      html.getAttribute("data-theme") || "")
            .toLowerCase();
        if (attr.includes("dark")) return true;
        if (attr.includes("light")) return false;
        if (html.classList.contains("dark") ||
            (body && body.classList.contains("dark"))) return true;
        try {
            const theme = window.frappe && frappe.ui &&
                ((frappe.ui.get_theme && frappe.ui.get_theme()) ||
                 frappe.ui.theme);
            if (theme && String(theme).toLowerCase().includes("dark"))
                return true;
            if (theme && String(theme).toLowerCase().includes("light"))
                return false;
        } catch (error) { /* theme API shape differs */ }
        const stored = stored_theme();
        if (stored === "dark") return true;
        if (stored === "light") return false;
        return !!(window.matchMedia &&
            matchMedia("(prefers-color-scheme: dark)").matches);
    }

    function tag(root) {
        const dark = is_dark();
        const scope = root && root.querySelectorAll ? root : document;
        const nodes = [];
        if (scope.classList &&
            (scope.classList.contains("ec-ui") ||
             scope.classList.contains("ec-search-panel")))
            nodes.push(scope);
        scope.querySelectorAll(".ec-ui, .ec-search-panel")
            .forEach(node => nodes.push(node));
        nodes.forEach(node => {
            node.classList.toggle("ec-dark", dark);
            node.classList.toggle("ec-light", !dark);
        });
    }

    window.ec_is_dark = is_dark;
    window.ec_tag_theme = tag;
    inject();
    tag(document);
    if (window.MutationObserver && document.body) {
        new MutationObserver(mutations => {
            mutations.forEach(mutation =>
                mutation.addedNodes.forEach(node => {
                    if (node.nodeType === 1) tag(node);
                }));
        }).observe(document.body, {childList: true, subtree: true});
        new MutationObserver(() => tag(document)).observe(
            document.documentElement,
            {attributes: true,
             attributeFilter: ["data-theme-mode", "data-theme", "class"]});
    }
    if (window.jQuery) {
        $(document).on("page-change", () => { inject(); tag(document); });
        $(document).ready(() => { inject(); tag(document); });
    }
})();
