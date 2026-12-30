/* Ecommerce Dashboard — landing page with the COD money picture.
 * All figures come from ecommerce_management.dashboard.get_dashboard;
 * this file only renders them with the shared ec-ui design language.
 *
 * The dashboard styles are injected from here as well as living in
 * public/css/ecommerce_management.css: on a bench where the asset
 * bundle is stale (app_include_css served from an old build), the
 * page otherwise renders with badges/buttons styled but KPI cards,
 * chart and panels completely unstyled. Injection is idempotent. */
window.ec_dashboard_css = `
.ec-ui,.ec-search-panel{--ec-surface:var(--card-bg,#ffffff);
--ec-surface-2:var(--control-bg,#f4f5f6);--ec-text:var(--text-color,#1f272e);
--ec-muted:var(--text-muted,#6c757d);--ec-border:var(--border-color,#e2e6e9)}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui,
.ec-ui[data-theme-mode="dark"]{--ec-surface:#232323;--ec-surface-2:#2b2b2b;
--ec-text:#f5f5f5;--ec-muted:#bdbdbd;--ec-border:#3f3f3f;color:var(--ec-text)}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui :is(.ec-summary,
.ec-table-wrap,.ec-table th,.ec-kpi,.ec-panel){background-color:#232323;
color:#f5f5f5;border-color:#3f3f3f}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui
:is(.ec-summary,.ec-table th){background-color:#2b2b2b}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui .ec-table td{
color:#f5f5f5;border-color:#3f3f3f}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui
:is(.btn-default,.btn:not(.btn-primary)){background-color:#2b2b2b;
color:#f5f5f5;border-color:#3f3f3f}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-ui :is(.ec-muted,
.ec-note,.ec-kpi-label,.ec-kpi-sub,.ec-section-title,.ec-chart-label,
.ec-chart-money,.ec-empty){color:#bdbdbd}
.ec-ui{font-size:13px;color:var(--ec-text);min-width:0}
.ec-ui p{margin:0 0 8px}
.ec-muted{color:var(--ec-muted);font-size:12px;margin-top:2px}
.ec-note{color:var(--ec-muted);font-size:12px;margin-top:4px}
.ec-money{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.ec-section-title{font-size:11px;font-weight:700;text-transform:uppercase;
letter-spacing:.05em;color:var(--ec-muted);margin:14px 0 8px}
.ec-summary{display:flex;gap:12px;align-items:flex-start;
justify-content:space-between;background:var(--ec-surface-2);
border:1px solid var(--ec-border);border-radius:8px;padding:10px 12px;
margin-bottom:10px}
.ec-summary p{margin:0}
.ec-toolbar{display:flex;gap:14px;flex-wrap:wrap;align-items:center;
border-top:1px solid var(--ec-border);border-bottom:1px solid var(--ec-border);
padding:8px 0;margin-bottom:8px}
.ec-group{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.ec-table-wrap{max-height:52vh;overflow:auto;border:1px solid var(--ec-border);
border-radius:8px;background:var(--ec-surface)}
.ec-table{margin:0;width:100%;border-collapse:separate;border-spacing:0;
font-size:13px}
.ec-table th{position:sticky;top:0;z-index:2;background:var(--ec-surface-2);
text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.04em;
color:var(--ec-muted);padding:8px 10px;
border-bottom:1px solid var(--ec-border);white-space:nowrap}
.ec-table td{padding:8px 10px;vertical-align:top;
border-bottom:1px solid var(--ec-border);overflow-wrap:anywhere}
.ec-table tbody tr:nth-child(even){background:rgba(127,127,127,.045)}
.ec-table tbody tr:hover{background:rgba(36,144,239,.06)}
.ec-table .ec-money{text-align:right}
.ec-badge{display:inline-block;padding:2px 9px;border-radius:999px;
font-size:11px;font-weight:600;line-height:1.6;white-space:nowrap}
.ec-badge-green{background:rgba(40,167,69,.14);color:#1e7e34}
.ec-badge-blue{background:rgba(36,144,239,.14);color:#1565c0}
.ec-badge-amber{background:rgba(255,152,0,.16);color:#9c5c00}
.ec-badge-red{background:rgba(220,53,69,.13);color:#b02a37}
.ec-badge-grey{background:rgba(127,127,127,.16);color:var(--ec-muted)}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-badge-green{color:#6fdc8c}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-badge-blue{color:#7ab8f5}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-badge-amber{color:#ffbe55}
:is([data-theme-mode="dark"],html.dark,body.dark) .ec-badge-red{color:#ff8585}
.ec-empty{padding:28px;text-align:center;color:var(--ec-muted)}
.ec-dashboard{width:100%;max-width:1600px;margin-inline:auto;box-sizing:border-box}
.ec-dashboard *{box-sizing:border-box}
.ec-dashboard-page .layout-main-section-wrapper,.ec-dashboard-page .layout-main-section{max-width:none;width:100%}
.ec-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;
margin-bottom:12px}
.ec-kpi{display:flex;flex-direction:column;align-items:flex-start;gap:2px;
text-align:left;cursor:pointer;background:var(--ec-surface);
color:var(--ec-text);border:1px solid var(--ec-border);border-radius:10px;
padding:14px 16px}
.ec-kpi:hover{border-color:var(--primary,#2490ef)}
.ec-kpi-label{font-size:11px;font-weight:700;text-transform:uppercase;
letter-spacing:.05em;color:var(--ec-muted)}
.ec-kpi-value{font-size:24px;font-weight:700;line-height:1.25;
font-variant-numeric:tabular-nums}
.ec-kpi-sub{font-size:12px;color:var(--ec-muted)}
.ec-panels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;
margin-bottom:12px}
.ec-panel{background:var(--ec-surface);color:var(--ec-text);
border:1px solid var(--ec-border);border-radius:10px;padding:6px 16px 16px;
min-width:0}
.ec-panel-wide{grid-column:1/-1}
.ec-panel .ec-table-wrap{max-height:none}
.ec-chart{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:8px;
align-items:end;margin-top:8px}
.ec-chart-week{text-align:center;min-width:0}
.ec-chart-bars{display:flex;align-items:flex-end;justify-content:center;gap:3px;
height:120px;border-bottom:1px solid var(--ec-border)}
.ec-bar{width:clamp(10px,2vw,28px);min-height:2px;border-radius:3px 3px 0 0}
.ec-bar-delivered{background:var(--primary,#2490ef)}
.ec-bar-returns{background:rgba(220,53,69,.75)}
.ec-chart-count{font-weight:600;margin-top:6px;font-variant-numeric:tabular-nums}
.ec-chart-label{color:var(--ec-muted);font-size:11px}
.ec-chart-money{color:var(--ec-muted);font-size:11px;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.ec-chart-legend{margin-top:10px}
@media (max-width:900px){.ec-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
.ec-panels{grid-template-columns:minmax(0,1fr)}.ec-kpi-value{font-size:20px}}
@media (max-width:560px){.ec-kpis{grid-template-columns:minmax(0,1fr)}
.ec-bar{width:10px}}`;

window.ec_dashboard_inject_styles = function () {
    if (document.getElementById("ec-dashboard-styles")) return;
    const style = document.createElement("style");
    style.id = "ec-dashboard-styles";
    style.textContent = window.ec_dashboard_css;
    document.head.appendChild(style);
};

frappe.pages["ec-dashboard"].on_page_load = function (wrapper) {
    window.ec_dashboard_inject_styles();
    $(wrapper).addClass("ec-dashboard-page");
    const page = frappe.ui.make_app_page({
        parent: wrapper, title: __("Ecommerce Dashboard"),
        single_column: true,
    });
    const box = $("<div class='ec-ui ec-dashboard'></div>").appendTo(page.main);
    page.set_primary_action(__("Refresh"), () => load(), "refresh");

    function load() {
        box.html("<div class='ec-empty'>" + __("Loading dashboard…") + "</div>");
        frappe.call({
            method: "ecommerce_management.dashboard.get_dashboard",
            type: "POST",
        }).then(r => render(r.message || {})).catch(() => {
            box.html("<div class='ec-empty'>" +
                __("Could not load the dashboard. Refresh the page, or run " +
                   "bench migrate and clear-cache after updating the app.") +
                "</div>");
        });
    }

    function render(data) {
        box.html(window.ec_dashboard_html(data));
        box.find("[data-route]").on("click", function () {
            const route = $(this).attr("data-route").split("|");
            frappe.set_route(...route);
        });
    }
    load();
};

/* Pure HTML builder (also used by the screenshot mocks). */
window.ec_dashboard_html = function (data) {
    const esc = frappe.utils.escape_html;
    const kpi = data.kpi || {}, settle = data.settlements || {};
    const orders = data.orders || {}, clearance = data.clearance;
    const exceptions = data.exceptions;
    const money = value => "PKR " + Number(value || 0).toLocaleString(
        "en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
    const badge = status => {
        const text = String(status || "Booked");
        const kind = text === "Delivered" ? "green"
            : /return|undelivered/i.test(text) ? "red"
            : /transit|delivery|booked/i.test(text) ? "amber" : "grey";
        return "<span class='ec-badge ec-badge-" + kind + "'>" +
            esc(text) + "</span>";
    };
    const card = (label, value, sub, route) =>
        "<button type='button' class='ec-kpi' data-route='" + route + "'>" +
        "<span class='ec-kpi-label'>" + esc(label) + "</span>" +
        "<span class='ec-kpi-value'>" + esc(value) + "</span>" +
        "<span class='ec-kpi-sub'>" + esc(sub) + "</span></button>";

    let html = "";
    (data.hints || []).forEach(hint => {
        html += "<div class='ec-summary'><p>" + esc(hint) + "</p></div>";
    });

    /* Headline figures include the historical-clearance opening
       balance (server-computed); label it so zero live parcels still
       show the money open from past parcels, without hiding the split. */
    const codOpening = Number(kpi.cod_opening || 0);
    const chargesOpening = Number(kpi.charges_opening || 0);
    const codSub = codOpening > 0 && !(kpi.cod_to_receive > 0)
        ? __("from historical clearance") + " · " +
          ((clearance || {}).delivered_not_cleared || 0) + " " +
          __("delivered parcels not settled yet")
        : (kpi.cod_headline_count ?? kpi.cod_to_receive_count ?? 0) + " " +
          __("delivered parcels not settled yet") +
          (codOpening > 0
              ? " · " + __("incl. historical opening balance") + " " +
                money(codOpening) : "");
    const chargesSub = chargesOpening > 0 && !(kpi.charges_open > 0)
        ? __("from historical clearance") + " · " + __("returns") + " " +
          money(kpi.returns_headline_charges)
        : (kpi.charges_open_count || 0) + " " + __("credit parcels") +
          " · " + __("returns") + " " +
          money(kpi.returns_headline_charges ??
                kpi.returns_open_charges) +
          (chargesOpening > 0
              ? " · " + __("incl. historical opening balance") + " " +
                money(chargesOpening) : "");

    html += "<div class='ec-kpis'>" +
        card(__("COD still to receive"),
             money(kpi.cod_headline ?? kpi.cod_to_receive),
             codSub, "List|EC Shipment") +
        card(__("COD collected this month"),
             money(settle.collected_month_gross),
             __("gross on") + " " + (settle.collected_month_count || 0) +
             " " + __("submitted settlements") + " · " +
             (settle.draft_count || 0) + " " + __("draft"),
             "List|EC Settlement") +
        card(__("Delivery charges open"),
             money(kpi.charges_headline ?? kpi.charges_open),
             chargesSub, "List|EC Shipment") +
        card(__("Pending dispatch"), String(orders.pending_dispatch || 0),
             __("imported orders") + ": " + (orders.imported_today || 0) +
             " " + __("today") + ", " + (orders.imported_week || 0) +
             " " + __("this week"), "List|Sales Order") +
        "</div>";

    html += "<div class='ec-toolbar'><div class='ec-group'>" +
        [["Shopify Orders", "List|Sales Order"],
         ["Products", "List|Item"],
         ["Product Bundles", "List|EC Product Bundle"],
         ["Shipments", "List|EC Shipment"],
         ["Booking Reviews", "List|EC Booking Review"],
         ["Settlements", "List|EC Settlement"],
         ["COD Overview", "query-report|EC COD Overview"],
         ["Couriers", "List|EC Courier"],
         ["Settings", "Form|EC Settings"]].map(([label, route]) =>
            "<button type='button' class='btn btn-default btn-sm' " +
            "data-route='" + route + "'>" + esc(__(label)) + "</button>"
        ).join("") + "</div></div>";

    const trend = data.trend || [];
    const peak = Math.max(1, ...trend.map(
        week => Math.max(week.delivered || 0, week.returns || 0)));
    html += "<div class='ec-panels'>" +
        "<section class='ec-panel ec-panel-wide'>" +
        "<div class='ec-section-title'>" +
        esc(__("Last 8 weeks — delivered vs returns, COD collected")) +
        "</div><div class='ec-chart'>" + trend.map(week =>
            "<div class='ec-chart-week'>" +
            "<div class='ec-chart-bars'>" +
            "<span class='ec-bar ec-bar-delivered' style='height:" +
            Math.round(100 * (week.delivered || 0) / peak) +
            "%' title='" + esc(week.delivered || 0) + "'></span>" +
            "<span class='ec-bar ec-bar-returns' style='height:" +
            Math.round(100 * (week.returns || 0) / peak) +
            "%' title='" + esc(week.returns || 0) + "'></span></div>" +
            "<div class='ec-chart-count'>" + (week.delivered || 0) +
            " / " + (week.returns || 0) + "</div>" +
            "<div class='ec-chart-label'>" + esc(week.label || "") + "</div>" +
            "<div class='ec-chart-money'>" + esc(money(week.collected)) +
            "</div></div>").join("") + "</div>" +
        "<div class='ec-chart-legend'>" +
        "<span class='ec-badge ec-badge-green'>" + esc(__("Delivered")) +
        "</span> <span class='ec-badge ec-badge-red'>" + esc(__("Returns")) +
        "</span> <span class='ec-muted'>" +
        esc(__("amount under each week is gross COD collected")) +
        "</span></div></section>";

    html += "<section class='ec-panel'><div class='ec-section-title'>" +
        esc(__("Parcels by status")) + "</div>" +
        ((kpi.by_status || []).length
            ? "<table class='ec-table'><tbody>" + kpi.by_status.map(row =>
                "<tr><td>" + badge(row.status) + "</td>" +
                "<td class='ec-money'>" + (row.count || 0) + "</td></tr>"
              ).join("") + "</tbody></table>"
            : "<div class='ec-empty'>" + esc(__("No shipments yet.")) +
              "</div>") +
        "<p class='ec-note'>" + esc(__("Delivered")) + ": " +
        (kpi.delivered_week || 0) + " " + esc(__("last 7 days")) + ", " +
        (kpi.delivered_month || 0) + " " + esc(__("last 30 days")) +
        " · " + esc(__("in transit")) + ": " + (kpi.in_transit_count || 0) +
        " (" + esc(money(kpi.in_transit_cod)) + ")</p></section>";

    html += "<section class='ec-panel'><div class='ec-section-title'>" +
        esc(__("Open balances and exceptions")) + "</div>" +
        "<table class='ec-table'><tbody>" +
        "<tr><td>" + esc(__("Returns with charges open")) + "</td>" +
        "<td class='ec-money'>" +
        (kpi.returns_headline_count ?? kpi.returns_open_count ?? 0) +
        " · " + esc(money(kpi.returns_headline_charges ??
                           kpi.returns_open_charges)) + "</td></tr>" +
        (clearance
            ? "<tr><td>" + esc(__("Historical clearance: COD still open")) +
              "</td><td class='ec-money'>" + esc(money(clearance.cod_open)) +
              "</td></tr>" +
              "<tr><td>" + esc(__("Historical clearance: charges open")) +
              "</td><td class='ec-money'>" +
              esc(money(clearance.charges_open)) + "</td></tr>" +
              "<tr><td>" + esc(__("Cutover date")) + "</td>" +
              "<td class='ec-money'>" + esc(clearance.cutover_date || "—") +
              "</td></tr>"
            : "<tr><td>" + esc(__("Historical clearance")) + "</td>" +
              "<td class='ec-money'>" + esc(__("not run yet")) +
              "</td></tr>") +
        (exceptions
            ? "<tr><td>" + esc(__("Latest booking review exceptions")) +
              "</td><td class='ec-money'>" + (exceptions.total || 0) +
              "</td></tr>" +
              "<tr><td>" + esc(__("Missing invoice / shipment")) + "</td>" +
              "<td class='ec-money'>" + (exceptions.missing_invoice || 0) +
              "</td></tr>"
            : "") +
        "</tbody></table></section></div>";

    const shipments = data.recent_shipments || [];
    html += "<div class='ec-panels'>" +
        "<section class='ec-panel'><div class='ec-section-title'>" +
        esc(__("Recent shipments")) + "</div>" +
        (shipments.length
            ? "<div class='ec-table-wrap'><table class='ec-table'><thead><tr>" +
              "<th>" + esc(__("CN")) + "</th><th>" + esc(__("Booked")) +
              "</th><th>" + esc(__("Status")) + "</th>" +
              "<th class='ec-money'>COD</th></tr></thead><tbody>" +
              shipments.map(row =>
                "<tr><td>" + esc(row.name) + "<div class='ec-muted'>" +
                esc(row.courier || "") + "</div></td><td>" +
                esc(row.booking_date || "") + "</td><td>" +
                badge(row.status) + "</td><td class='ec-money'>" +
                esc(money(row.cod)) + "</td></tr>").join("") +
              "</tbody></table></div>"
            : "<div class='ec-empty'>" + esc(__("No shipments yet.")) +
              "</div>") + "</section>";

    const settlements = data.recent_settlements || [];
    html += "<section class='ec-panel'><div class='ec-section-title'>" +
        esc(__("Recent settlements")) + "</div>" +
        (settlements.length
            ? "<div class='ec-table-wrap'><table class='ec-table'><thead><tr>" +
              "<th>" + esc(__("Settlement")) + "</th><th>" + esc(__("Date")) +
              "</th><th>" + esc(__("State")) + "</th>" +
              "<th class='ec-money'>" + esc(__("Gross")) +
              "</th></tr></thead><tbody>" +
              settlements.map(row =>
                "<tr><td>" + esc(row.name) + "<div class='ec-muted'>" +
                esc(row.courier || "") + "</div></td><td>" +
                esc(row.posting_date || "") + "</td><td>" +
                (row.docstatus === 1
                    ? "<span class='ec-badge ec-badge-green'>" +
                      esc(__("Submitted")) + "</span>"
                    : "<span class='ec-badge ec-badge-amber'>" +
                      esc(__("Draft")) + "</span>") +
                "</td><td class='ec-money'>" + esc(money(row.gross)) +
                "</td></tr>").join("") + "</tbody></table></div>"
            : "<div class='ec-empty'>" + esc(__("No settlements yet.")) +
              "</div>") + "</section></div>";
    return html;
};
