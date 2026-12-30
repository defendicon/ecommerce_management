(() => {
    const esc = value => frappe.utils.escape_html(String(value ?? ""));

    async function openShopifyOrders() {
        const dialog = new frappe.ui.Dialog({
            title: __("Shopify Orders — confirm on WhatsApp, then import"),
            size: "extra-large",
            fields: [{fieldtype: "HTML", fieldname: "orders"}],
            primary_action_label: __("Import selected as Sales Orders"),
            async primary_action() {
                const ids = Array.from(box.find("input.ec-shopify-order:checked"),
                    el => orders[Number(el.value)].id);
                if (!ids.length || ids.length > 20) {
                    return frappe.msgprint(__("Select 1 to 20 confirmed orders."));
                }
                const listing = ids.map(id => {
                    const order = orders.find(row => row.id === id);
                    return esc(order.name) + " · " + esc(order.buyer) + " · PKR " + esc(order.total);
                }).join("<br>");
                frappe.confirm(__("Import {0} WhatsApp-confirmed orders as submitted Sales Orders?",
                    [ids.length]) + "<br>" + listing, async () => {
                    const button = dialog.get_primary_btn();
                    button.prop("disabled", true);
                    try {
                        const {message: created} = await frappe.call({
                            method: "ecommerce_management.orders.import_shopify_orders",
                            args: {order_ids: JSON.stringify(ids)}, freeze: true
                        });
                        dialog.hide();
                        frappe.show_alert({
                            message: __("Imported: {0}", [created.map(row => row.sales_order).join(", ")]),
                            indicator: "green"
                        });
                        if (cur_list && cur_list.doctype === "Sales Order") cur_list.refresh();
                    } finally {
                        button.prop("disabled", false);
                    }
                });
            }
        });
        const box = dialog.fields_dict.orders.$wrapper;
        let orders = [];
        async function load() {
            box.html("<p class='text-muted'>" + __("Loading open Shopify orders…") + "</p>");
            const {message} = await frappe.call({
                method: "ecommerce_management.orders.list_shopify_orders",
                args: {limit: 50}, freeze: true
            });
            orders = message || [];
            if (!orders.length) {
                box.html("<p>" + __("No open, unfulfilled Shopify orders.") + "</p>");
                return;
            }
            const body = orders.map((order, i) => {
                const badge = order.already_imported
                    ? "<span class='indicator-pill green'>" + __("Imported") + " " +
                      esc(order.sales_order || "") + "</span>"
                    : "<span class='indicator-pill orange'>" + __("New") + "</span>";
                const check = order.already_imported ? "" :
                    "<input type='checkbox' class='ec-shopify-order' value='" + i +
                    "' aria-label='" + __("Select order") + " " + esc(order.name) + "'>";
                return "<tr><td>" + check + "</td>" +
                    [order.name, String(order.created_at || "").slice(0, 10), order.buyer,
                     order.phone, order.city, order.items_count, order.total,
                     order.financial_status].map(value => "<td>" + esc(value) + "</td>").join("") +
                    "<td>" + badge + "</td></tr>";
            }).join("");
            box.html(
                "<p>" + __("Open, unfulfilled orders, newest first. Import only after WhatsApp confirmation.") + "</p>" +
                "<button type='button' class='btn btn-default btn-xs ec-shopify-refresh'>" +
                __("Refresh") + "</button> " +
                "<span class='ec-shopify-count text-muted'></span>" +
                "<div class='table-responsive' style='max-height:55vh;overflow:auto;margin-top:8px'>" +
                "<table class='table table-bordered'><thead><tr><th></th><th>" + __("Order") +
                "</th><th>" + __("Date") + "</th><th>" + __("Buyer") + "</th><th>" + __("Phone") +
                "</th><th>" + __("City") + "</th><th>" + __("Items") + "</th><th>" + __("Total PKR") +
                "</th><th>" + __("Payment") + "</th><th>" + __("Status") +
                "</th></tr></thead><tbody>" + body + "</tbody></table></div>");
            const count = () => box.find(".ec-shopify-count").text(
                box.find("input.ec-shopify-order:checked").length + " " + __("selected"));
            box.off("change.ec-shopify").on("change.ec-shopify", "input.ec-shopify-order", count);
            box.find(".ec-shopify-refresh").on("click", load);
            count();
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
