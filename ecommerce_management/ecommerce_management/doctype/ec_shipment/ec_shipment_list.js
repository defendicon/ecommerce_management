frappe.listview_settings["EC Shipment"] = {
    onload(list) {
        if (frappe.model.can_create("EC Shipment")) {
            list.page.add_inner_button(__("Bulk Slips"), () => {
                const input = new frappe.ui.Dialog({
                    title: __("Bulk Slips"),
                    fields: [
                        {fieldname:"courier", fieldtype:"Link", options:"EC Courier", label:__("Courier"),
                            reqd:1, get_query:()=>({filters:{enabled:1}})},
                        {fieldname:"terms", fieldtype:"Select", options:"Credit\nPaid at booking",
                            default:"Credit", label:__("Booking Terms"), reqd:1},
                        {fieldname:"review", fieldtype:"Link", options:"EC Booking Review",
                            label:__("PostEx Excel Review (optional)"), depends_on:'eval:doc.courier=="PostEx"'},
                        {fieldname:"booking_date", fieldtype:"Date", label:__("Booking Date"),
                            default:frappe.datetime.get_today(), depends_on:"eval:!doc.review"},
                        {fieldname:"text", fieldtype:"Small Text", label:__("Paste up to 100 rows"), reqd:1,
                            description:__("One line per slip. Paste invoice ID, full CN and fee. With Excel review paste only invoice ID and full CN. Use tabs or spaces.")}
                    ],
                    primary_action_label: __("Preview"),
                    async primary_action(values) {
                        const args = {...values};
                        if (args.courier !== "PostEx") delete args.review;
                        const method = "ecommerce_management.bulk_actions.slips";
                        const {message: rows} = await frappe.call({method, args, freeze:true});
                        const esc = x => frappe.utils.escape_html(String(x));
                        const body = rows.map(r=>"<tr><td>"+esc(r.invoice)+"</td><td>"+
                            esc(r.tracking)+"</td><td>"+esc(r.booking_date)+
                            "</td><td class='ec-money'>"+esc(r.fee)+
                            "</td><td class='ec-money'>"+esc(r.cod)+"</td></tr>").join("");
                        frappe.confirm(
                            "<div class='ec-ui'><div class='ec-summary'><div>"+
                            "<div class='ec-title'>"+esc(args.courier)+" · "+esc(args.terms)+"</div>"+
                            "<p class='ec-note'>"+
                            __("Check each COD and fee. Confirm to lock these bookings. No payment.")+
                            "</p></div></div>"+
                            "<div class='ec-table-wrap'><table class='ec-table'><thead>"+
                            "<tr><th>Invoice</th><th>CN</th><th>Date</th>"+
                            "<th class='ec-money'>Fee</th><th class='ec-money'>COD</th></tr></thead>"+
                            "<tbody>"+body+"</tbody></table></div></div>", async ()=>{
                                await frappe.call({method,args:{...args,confirmed:JSON.stringify(rows)},freeze:true});
                                input.hide();
                                list.refresh();
                                frappe.show_alert({message:__("Shipments recorded: {0}",[rows.length]),indicator:"green"});
                            });
                    }
                });
                input.show();
            });
        }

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
