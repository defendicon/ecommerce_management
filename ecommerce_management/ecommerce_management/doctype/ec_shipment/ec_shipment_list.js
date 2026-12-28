frappe.listview_settings["EC Shipment"] = {
    onload(list) {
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
