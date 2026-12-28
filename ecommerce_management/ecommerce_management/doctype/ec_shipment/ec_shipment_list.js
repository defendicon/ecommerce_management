frappe.listview_settings["EC Shipment"] = {
    onload(list) {
        if (["Accounts Manager", "System Manager"].some(role => frappe.user.has_role(role))) {
            list.page.add_inner_button(__("Verify Deliveries"), () => {
                const shipments = list.get_checked_items().map(row => row.name);
                if (!shipments.length || shipments.length > 50) {
                    return frappe.msgprint(__("Select 1 to 50 shipments first."));
                }
                frappe.prompt([{fieldname: "evidence", fieldtype: "Data",
                    label: __("Delivery evidence reference for all selected parcels"), reqd: 1}],
                    ({evidence}) => frappe.confirm(
                        __("Mark these shipments Delivered? This changes shipment records.") +
                        "<br>" + shipments.map(cn => frappe.utils.escape_html(cn)).join(", "),
                        async () => {
                            const {message: count} = await frappe.call({
                                method: "ecommerce_management.api.verify_batch",
                                args: {shipments: JSON.stringify(shipments), evidence}, freeze: true
                            });
                            frappe.show_alert({message: __("Deliveries verified: {0}", [count]), indicator: "green"});
                            list.refresh();
                        }), __("Verify courier evidence"), __("Review"));
            });
        }

        for (const [label, type, name] of [
            ["New Settlement", "EC Settlement"],
            ["Review Excel", "EC Booking Review"],
            ["Settings", "EC Settings", "EC Settings"]
        ]) {
            if (frappe.model.can_read(type)) {
                list.page.add_inner_button(__(label), () => name
                    ? frappe.set_route("Form", type, name) : frappe.new_doc(type));
            }
        }
        list.page.add_inner_button(__("COD Overview"), () =>
            frappe.set_route("query-report", "EC COD Overview"));
    }
};
