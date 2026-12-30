/* Ecommerce Dashboard — landing page with the COD money picture.
 * All figures come from ecommerce_management.dashboard.get_dashboard;
 * this file only renders them with the shared ec-ui design language. */
frappe.pages["ec-dashboard"].on_page_load = function (wrapper) {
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

    html += "<div class='ec-kpis'>" +
        card(__("COD still to receive"), money(kpi.cod_to_receive),
             (kpi.cod_to_receive_count || 0) + " " +
             __("delivered parcels not settled yet"), "List|EC Shipment") +
        card(__("COD collected this month"),
             money(settle.collected_month_gross),
             __("gross on") + " " + (settle.collected_month_count || 0) +
             " " + __("submitted settlements") + " · " +
             (settle.draft_count || 0) + " " + __("draft"),
             "List|EC Settlement") +
        card(__("Delivery charges open"), money(kpi.charges_open),
             (kpi.charges_open_count || 0) + " " +
             __("credit parcels") + " · " + __("returns") + " " +
             money(kpi.returns_open_charges), "List|EC Shipment") +
        card(__("Pending dispatch"), String(orders.pending_dispatch || 0),
             __("imported orders") + ": " + (orders.imported_today || 0) +
             " " + __("today") + ", " + (orders.imported_week || 0) +
             " " + __("this week"), "List|Sales Order") +
        "</div>";

    html += "<div class='ec-toolbar'><div class='ec-group'>" +
        [["Shopify Orders", "List|Sales Order"],
         ["Products", "List|Item"],
         ["Booking Reviews", "List|EC Booking Review"],
         ["Settlements", "List|EC Settlement"],
         ["COD Overview", "query-report|EC COD Overview"],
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
        "<td class='ec-money'>" + (kpi.returns_open_count || 0) + " · " +
        esc(money(kpi.returns_open_charges)) + "</td></tr>" +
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
