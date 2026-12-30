(() => {
    const esc = value => frappe.utils.escape_html(String(value ?? ""));

    async function openShopifyOrders() {
        const dialog = new frappe.ui.Dialog({
            title: __("Shopify Orders — confirm on WhatsApp, then import"),
            size: "extra-large",
            fields: [{fieldtype: "HTML", fieldname: "orders"}],
            primary_action_label: __("Import selected as Sales Orders"),
            async primary_action() {
                const selected = Array.from(
                    box.find("input.ec-shopify-order:checked"),
                    el => orders[Number(el.value)]);
                if (!selected.length || selected.length > 20) {
                    return frappe.msgprint(__("Select 1 to 20 confirmed orders."));
                }
                const oldSelected = selected.filter(order => order.old);
                if (!confirmArmed) {
                    confirmArmed = true;
                    const listing = selected.map(order =>
                        esc(order.name) + " · " + esc(order.buyer) +
                        " · PKR " + esc(order.total) +
                        (order.old ? " · " + __("OLD — before cutover") : "")
                    ).join("<br>");
                    box.find(".ec-shopify-confirm").html(
                        "<div class='ec-warning'><strong>" +
                        (oldSelected.length
                            ? __("{0} selected order(s) are OLD — created before the cutover date {1}. They may already be delivered and cleared. Import only if you are sure; otherwise fulfil/archive them in Shopify.",
                                 [oldSelected.length,
                                  esc(oldSelected[0].cutover_date || "")])
                            : __("Import {0} WhatsApp-confirmed orders as submitted Sales Orders?",
                                 [selected.length])) +
                        "</strong><br>" + listing + "<br>" +
                        __("Click the import button again to confirm.") +
                        "</div>").show();
                    dialog.get_primary_btn().text(
                        oldSelected.length
                            ? __("Click again to import OLD orders")
                            : __("Click again to confirm import"));
                    return;
                }
                const button = dialog.get_primary_btn();
                button.prop("disabled", true);
                try {
                    const {message: created} = await frappe.call({
                        method: "ecommerce_management.orders.import_shopify_orders",
                        args: {order_ids: JSON.stringify(
                                   selected.map(order => order.id)),
                               confirm_old: oldSelected.length ? 1 : 0},
                        freeze: true
                    });
                    dialog.hide();
                    frappe.show_alert({
                        message: __("Imported: {0}", [created.map(row => row.sales_order).join(", ")]),
                        indicator: "green"
                    });
                    if (cur_list && cur_list.doctype === "Sales Order") cur_list.refresh();
                } catch (error) {
                    confirmArmed = false;
                    box.find(".ec-shopify-confirm").html(
                        "<div class='ec-warning'>" +
                        esc(error.message || __("Import failed.")) +
                        "</div>").show();
                } finally {
                    button.prop("disabled", false);
                }
            }
        });
        const box = dialog.fields_dict.orders.$wrapper;
        let orders = [];
        let confirmArmed = false;
        let filter = "all";
        let query = "";
        const SEARCH_ICON = "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' " +
            "stroke-width='2' stroke-linecap='round'><circle cx='11' cy='11' r='7'/>" +
            "<path d='m21 21-4.3-4.3'/></svg>";
        function render() {
            const imported = orders.filter(order => order.already_imported).length;
            const old = orders.filter(order => order.old && !order.already_imported).length;
            const cutover = (orders.find(order => order.cutover_date) || {}).cutover_date;
            const counts = {all: orders.length,
                            new: orders.length - imported - old,
                            imported, old};
            const tabs = [["all", __("All")], ["new", __("New")],
                          ["old", __("Old")], ["imported", __("Imported")]]
                .map(([key, label]) => "<button type='button' class='ec-tab" +
                    (filter === key ? " active" : "") + "' data-filter='" + key + "'>" + label +
                    "<span class='ec-count'>" + counts[key] + "</span></button>").join("");
            const body = orders.map((order, i) => {
                const badge = order.already_imported
                    ? "<span class='ec-badge ec-badge-green'>" + __("Imported") + " " +
                      esc(order.sales_order || "") + "</span>"
                    : order.old
                    ? "<span class='ec-badge ec-badge-red'>" +
                      __("Old — before cutover") + "</span>"
                    : "<span class='ec-badge ec-badge-amber'>" + __("New") + "</span>";
                const check = order.already_imported ? "" :
                    "<input type='checkbox' class='ec-shopify-order' value='" + i +
                    "' aria-label='" + __("Select order") + " " + esc(order.name) + "'>";
                return "<tr data-index='" + i + "'" +
                    (order.old && !order.already_imported
                        ? " class='ec-row-old'" : "") +
                    "><td>" + check + "</td>" +
                    "<td><span class='ec-title'>" + esc(order.name) + "</span></td>" +
                    [String(order.created_at || "").slice(0, 10), order.buyer,
                     order.phone, order.city, order.items_count]
                        .map(value => "<td>" + esc(value) + "</td>").join("") +
                    "<td class='ec-money'>" + esc(order.total) + "</td>" +
                    "<td>" + esc(order.financial_status) + "</td>" +
                    "<td>" + badge + "</td></tr>";
            }).join("");
            box.html("<div class='ec-ui'>" +
                "<div class='ec-summary'><div>" +
                "<div class='ec-title'>" + orders.length + " " + __("open orders") + " · " +
                counts.new + " " + __("new") + " · " + old + " " + __("old") +
                " · " + imported + " " + __("imported") + "</div>" +
                (old
                    ? "<p class='ec-note'>" + __("{0} order(s) were created before the cutover date {1} and are marked Old. They may already be delivered/cleared — fulfil or archive them in Shopify instead of importing.", [old, esc(cutover || "")]) + "</p>"
                    : "") +
                "<p class='ec-note'>" +
                __("Open, unfulfilled orders, newest first. Import only after WhatsApp confirmation.") +
                "</p></div></div>" +
                "<div class='ec-tabs'>" + tabs +
                "<div class='ec-search ec-search-inline ec-tabs-end'>" + SEARCH_ICON +
                "<input type='text' class='form-control input-sm ec-shopify-search' value='" +
                esc(query).replace(/'/g, "&#39;") +
                "' placeholder='" + __("Search order, buyer, phone or city…") +
                "' aria-label='" + __("Search orders") + "'></div></div>" +
                "<div class='ec-toolbar'><div class='ec-group'>" +
                "<button type='button' class='btn btn-default btn-sm ec-shopify-refresh'>" +
                __("Refresh") + "</button></div>" +
                "<span class='ec-selected-count ec-shopify-count'></span></div>" +
                "<div class='ec-shopify-confirm' style='display:none'></div>" +
                (orders.length
                    ? "<div class='ec-table-wrap ec-shopify-wrap'><table class='ec-table'><thead><tr><th></th><th>" +
                      __("Order") + "</th><th>" + __("Date") + "</th><th>" + __("Buyer") +
                      "</th><th>" + __("Phone") + "</th><th>" + __("City") + "</th><th>" +
                      __("Items") + "</th><th class='ec-money'>" + __("Total PKR") +
                      "</th><th>" + __("Payment") + "</th><th>" + __("Status") +
                      "</th></tr></thead><tbody>" + body + "</tbody></table></div>" +
                      "<div class='ec-empty ec-shopify-empty' style='display:none'>" +
                      __("No orders match this filter.") + "</div>"
                    : "<div class='ec-empty'>" +
                      __("No open, unfulfilled Shopify orders.") + "</div>") +
                "</div>");
            const count = () => {
                const checked = box.find("input.ec-shopify-order:checked");
                const oldChecked = Array.from(checked,
                    el => orders[Number(el.value)]).filter(o => o.old).length;
                box.find(".ec-shopify-count").text(
                    checked.length + " " + __("selected") +
                    (oldChecked ? " · " + oldChecked + " " + __("OLD") : ""));
            };
            // Filtering only hides rows: checkbox values keep pointing at
            // `orders` indexes and checked rows stay selected/importable.
            const applyFilter = () => {
                const needle = query.trim().toLowerCase();
                let visible = 0;
                box.find("tr[data-index]").each(function () {
                    const order = orders[Number(this.dataset.index)];
                    const inTab = filter === "all" ||
                        (filter === "imported" && order.already_imported) ||
                        (filter === "old" && order.old && !order.already_imported) ||
                        (filter === "new" && !order.old && !order.already_imported);
                    const inSearch = !needle || [order.name, order.buyer, order.phone, order.city]
                        .some(value => String(value ?? "").toLowerCase().includes(needle));
                    const show = inTab && inSearch;
                    this.style.display = show ? "" : "none";
                    if (show) visible++;
                });
                box.find(".ec-shopify-wrap").toggle(visible > 0);
                box.find(".ec-shopify-empty").toggle(orders.length > 0 && visible === 0);
            };
            box.off(".ec-shopify")
                .on("change.ec-shopify", "input.ec-shopify-order", () => {
                    confirmArmed = false;
                    box.find(".ec-shopify-confirm").hide();
                    count();
                })
                .on("click.ec-shopify", ".ec-shopify-refresh", load)
                .on("click.ec-shopify", ".ec-tab", function () {
                    filter = this.dataset.filter;
                    box.find(".ec-tab").removeClass("active");
                    $(this).addClass("active");
                    applyFilter();
                })
                .on("input.ec-shopify", ".ec-shopify-search", function () {
                    query = this.value;
                    applyFilter();
                });
            count();
            applyFilter();
        }
        async function load() {
            box.html("<div class='ec-ui'><div class='ec-empty'>" +
                __("Loading open Shopify orders…") + "</div></div>");
            const {message} = await frappe.call({
                method: "ecommerce_management.orders.list_shopify_orders",
                args: {limit: 50}, freeze: true
            });
            orders = message || [];
            render();
        }
        dialog.show();
        await load();
    }

    window.ec_open_shopify_orders = openShopifyOrders;

    const previous = frappe.listview_settings["Sales Order"] || {};
    const previous_onload = previous.onload;
    frappe.listview_settings["Sales Order"] = {
        ...previous,
        onload(listview) {
            if (previous_onload) previous_onload(listview);
            if (frappe.model.can_create("Sales Order")) {
                listview.page.add_inner_button(__("Shopify Orders"), openShopifyOrders);
            }
        }
    };
})();
