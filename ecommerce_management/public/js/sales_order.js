(() => {
    const esc = value => frappe.utils.escape_html(String(value ?? ""));

    function dispatchDialog(frm, state) {
        const doc = frm.doc;
        const dialog = new frappe.ui.Dialog({
            title: __("Dispatch Order"),
            size: "large",
            fields: [
                {fieldtype: "Link", fieldname: "courier", options: "EC Courier",
                    label: __("Courier"), reqd: 1, default: state.default_courier,
                    get_query: () => ({filters: {enabled: 1}})},
                {fieldtype: "Data", fieldname: "tracking",
                    label: __("PostEx slip / shipment number"), reqd: 1,
                    default: doc.custom_ec_cn || ""},
                {fieldtype: "Column Break"},
                {fieldtype: "Date", fieldname: "booking_date", label: __("Dispatch date"),
                    reqd: 1, default: frappe.datetime.get_today()},
                {fieldtype: "Select", fieldname: "terms", label: __("Booking terms"), reqd: 1,
                    options: "Credit\nPaid at booking", default: "Credit",
                    description: __("PostEx parcels are normally booked on credit.")},
                {fieldtype: "Currency", fieldname: "fee",
                    label: __("Booking charges (PKR)"), reqd: 1, default: 0, precision: 2},
                {fieldtype: "Currency", fieldname: "cod", label: __("COD on slip (PKR)"),
                    reqd: 1, default: state.cod, precision: 2,
                    description: __("Use zero for a non-COD parcel.")},
                {fieldtype: "Section Break"},
                {fieldtype: "HTML", fieldname: "notice",
                    options: "<div class='ec-ui'><div class='ec-summary'><p>" + __("Creates and submits the Delivery Note and invoice, " +
                        "then records the shipment. Stock leaves the warehouse.") + "</p></div></div>"}
            ],
            primary_action_label: __("Review dispatch"),
            primary_action(values) {
                const args = {
                    sales_order: doc.name, courier: values.courier,
                    tracking: String(values.tracking || "").trim(),
                    booking_date: values.booking_date, terms: values.terms,
                    fee: values.fee, cod: values.cod
                };
                const summary = [doc.name, state.shopify_order, state.buyer, args.courier,
                    args.tracking, args.booking_date, args.terms,
                    "Fee PKR " + args.fee, "COD PKR " + args.cod]
                    .filter(Boolean).map(esc).join(" · ");
                frappe.confirm(__("Dispatch this order?") + "<br>" + summary, async () => {
                    if (frm.doc !== doc || frm.is_dirty()) {
                        return frappe.msgprint(__("Reload the saved Sales Order."));
                    }
                    const button = dialog.get_primary_btn();
                    button.prop("disabled", true);
                    try {
                        const {message: result} = await frappe.call({
                            method: "ecommerce_management.dispatch.dispatch",
                            args, freeze: true
                        });
                        dialog.hide();
                        frappe.show_alert({
                            message: __("Dispatched: {0} · {1}",
                                [result.delivery_note, result.invoice]),
                            indicator: "green"
                        });
                        await frm.reload_doc();
                    } finally {
                        button.prop("disabled", false);
                    }
                });
            }
        });
        dialog.show();
    }

    async function update(frm) {
        const doc = frm.doc;
        const generation = frm.__ec_so_generation = (frm.__ec_so_generation || 0) + 1;
        frm.remove_custom_button(__("Dispatch Order"), __("Ecommerce"));
        frm.remove_custom_button(__("View Shipment"), __("Ecommerce"));
        frm.remove_custom_button(__("View Delivery Note"), __("Ecommerce"));
        frm.remove_custom_button(__("View Invoice"), __("Ecommerce"));
        if (doc.docstatus !== 1 || !frappe.model.can_read("EC Shipment")) return;
        let state;
        try {
            ({message: state} = await frappe.call({
                method: "ecommerce_management.dispatch.dispatch_state",
                args: {sales_order: doc.name}
            }));
        } catch (error) {
            return; // Not the configured online customer; stay out of the way.
        }
        if (frm.doc !== doc || generation !== frm.__ec_so_generation || !state) return;
        if (state.shipment) {
            frm.dashboard.add_indicator(__("Dispatched") + " · " + esc(state.shipment), "green");
            frm.add_custom_button(__("View Shipment"),
                () => frappe.set_route("Form", "EC Shipment", state.shipment), __("Ecommerce"));
            if (state.delivery_note) {
                frm.add_custom_button(__("View Delivery Note"),
                    () => frappe.set_route("Form", "Delivery Note", state.delivery_note), __("Ecommerce"));
            }
            if (state.invoice) {
                frm.add_custom_button(__("View Invoice"),
                    () => frappe.set_route("Form", "Sales Invoice", state.invoice), __("Ecommerce"));
            }
        } else if (state.can_dispatch) {
            frm.dashboard.add_indicator(__("Not dispatched"), "orange");
            frm.add_custom_button(__("Dispatch Order"), () => {
                if (frm.is_dirty()) return frappe.msgprint(__("Save the Sales Order first."));
                dispatchDialog(frm, state);
            }, __("Ecommerce"));
        }
    }

    frappe.ui.form.on("Sales Order", {refresh: update});
})();
