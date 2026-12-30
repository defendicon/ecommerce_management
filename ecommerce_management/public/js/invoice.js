(() => {
    const fields = ["order", "buyer", "phone", "cn", "fee", "terms"].map(k => "custom_ec_" + k);
    async function showHistory(phone) {
        if (!phone) return frappe.msgprint(__("Enter the buyer's mobile number first."));
        const {message: rows} = await frappe.call({
            method: "ecommerce_management.api.buyer_history", args: {phone}, freeze: true
        });
        if (!rows.length) return frappe.msgprint(__("No matching submitted invoices visible."));
        const safe = x => frappe.utils.escape_html(String(x ?? "—"));
        const body = rows.map(r => {
            const badge = !r.delivery
                ? "<span class='ec-badge ec-badge-grey'>" + safe(r.delivery) + "</span>"
                : "<span class='ec-badge " +
                  (r.delivery === "Delivered" ? "ec-badge-green" : "ec-badge-amber") + "'>" +
                  safe(r.delivery) + "</span>";
            return "<tr><td>" + safe(r.posting_date) + "</td>" +
                "<td><span class='ec-title'>" + safe(r.name) + "</span></td><td>" +
                safe(r.custom_ec_order) + "</td><td>" + safe(r.custom_ec_cn) +
                "</td><td>" + badge + "</td>" +
                "<td class='ec-money'>" + safe(r.grand_total) + "</td>" +
                "<td class='ec-money'>" + safe(r.outstanding_amount) + "</td></tr>";
        });
        const panel = new frappe.ui.Dialog({title: __("Buyer History"), size: "extra-large",
            fields: [{fieldtype: "HTML", fieldname: "results"}]});
        panel.fields_dict.results.$wrapper.html(
            "<div class='ec-ui'><div class='ec-summary'><div>" +
            "<div class='ec-title'>" + __("Latest {0} matching submitted invoices (up to 50)",
                [rows.length]) + "</div>" +
            "<p class='ec-note'>" + __("Amounts in PKR.") + "</p></div></div>" +
            "<div class='ec-table-wrap'><table class='ec-table'><thead><tr><th>Date</th><th>Invoice</th>" +
            "<th>Order</th><th>Tracking</th><th>Delivery</th>" +
            "<th class='ec-money'>Total</th><th class='ec-money'>Outstanding</th>" +
            "</tr></thead><tbody>" + body.join("") + "</tbody></table></div></div>");
        panel.show();
    }

    function details(frm) {
        const doc = frm.doc;
        const customer = doc.customer;
        const inputs = (doc.custom_ec_cn || doc.custom_ec_fee ? fields : fields.slice(0, 3)).map(fieldname => {
            const {label, fieldtype, options} = frm.fields_dict[fieldname].df;
            return {fieldname, label, fieldtype, options, default: doc[fieldname] || (fieldname === "custom_ec_terms" && !doc.docstatus ? "Credit" : doc[fieldname]),
                read_only: doc.docstatus === 1};
        });
        const dialog = new frappe.ui.Dialog({
            title: __("E-Commerce Details"), size: inputs.length > 3 ? "large" : "small",
            fields: inputs.length === 3 ? inputs : [...inputs.slice(0, 3), {fieldtype: "Column Break"}, ...inputs.slice(3)],
            secondary_action_label: __("Buyer History"),
            secondary_action: () => showHistory(dialog.get_value("custom_ec_phone")),
            primary_action_label: doc.docstatus === 1 ? __("Close") : __("Apply to invoice"),
            async primary_action(values) {
                if (doc.docstatus === 1 || frm.doc !== doc || doc.customer !== customer) return dialog.hide();
                const changes = {};
                for (const f of inputs) {
                    if (!f.read_only) changes[f.fieldname] = values[f.fieldname] ?? null;
                }
                await frm.set_value(changes);
                dialog.hide();
            }
        });
        dialog.show();
    }

    function book(frm, defaultCourier) {
        const doc = frm.doc;
        if (frm.is_dirty()) return frappe.msgprint(__("Save the invoice before booking."));
        const dialog = new frappe.ui.Dialog({
            title: __("Book Shipment"), size: "large",
            fields: [
                {fieldtype: "Link", fieldname: "courier", options: "EC Courier", label: __("Courier"),
                    reqd: 1, default: defaultCourier, get_query: () => ({filters: {enabled: 1}})},
                {fieldtype: "Data", fieldname: "tracking", label: __("Courier tracking number"), reqd: 1,
                    default: doc.custom_ec_cn || "", read_only: Boolean(doc.custom_ec_cn)},
                {fieldtype: "Column Break"},
                {fieldtype: "Date", fieldname: "booking_date", label: __("Booking date"), reqd: 1,
                    default: frappe.datetime.get_today()},
                {fieldtype: "Select", fieldname: "terms", label: __("Booking terms"), reqd: 1,
                    options: "Credit\nPaid at booking\nAlready Accounted", default: doc.custom_ec_terms || "Credit"},
                {fieldtype: "Link", fieldname: "booking_journal", label: __("Booking Journal Entry"),
                    options: "Journal Entry", depends_on: 'eval:doc.terms=="Already Accounted"',
                    mandatory_depends_on: 'eval:doc.terms=="Already Accounted"',
                    get_query: () => ({filters: {company: doc.company, docstatus: 1}}),
                    description: __("Verify the original slip. This fee will be excluded from cuttings.")},
                {fieldtype: "Currency", fieldname: "fee", label: __("Actual booking charges (PKR)"),
                    reqd: 1, default: doc.custom_ec_fee || 0, precision: 2},
                {fieldtype: "Currency", fieldname: "cod", label: __("COD on slip (PKR)"),
                    reqd: 1, default: Math.max(0, doc.outstanding_amount), precision: 2,
                    description: __("Use zero for a non-COD parcel. Check the slip before confirming.")},
                {fieldtype: "Section Break"},
                {fieldtype: "HTML", fieldname: "notice",
                    options: "<div class='ec-ui'><p class='ec-note'>" +
                        __("Records the slip only. No pickup or payment.") + "</p></div>"}
            ],
            primary_action_label: __("Review booking"),
            primary_action(values) {
                const args = {invoice: doc.name, courier: values.courier, tracking: String(doc.custom_ec_cn || values.tracking || "").trim(),
                    booking_date: values.booking_date, terms: values.terms, fee: values.fee, cod: values.cod};
                if (values.terms === "Already Accounted") {
                    if (!values.booking_journal) return frappe.msgprint(__("Choose a Journal Entry."));
                    args.booking_journal = values.booking_journal;
                }
                const summary = [doc.name, args.courier, args.tracking, args.booking_date, args.terms,
                    ...(args.booking_journal ? [args.booking_journal] : []),
                    "Fee PKR " + args.fee, "COD PKR " + args.cod].map(x => frappe.utils.escape_html(String(x))).join(" · ");
                frappe.confirm(__("Update this invoice and create a locked shipment?") + "<br>" + summary, async () => {
                    if (frm.doc !== doc || frm.is_dirty()) return frappe.msgprint(__("Reload the saved invoice."));
                    const button = dialog.get_primary_btn();
                    button.prop("disabled", true);
                    try {
                        const {message: name} = await frappe.call({
                            method: "ecommerce_management.booking.book", args, freeze: true
                        });
                        if (name) {
                            dialog.hide();
                            frappe.show_alert({message: __("Shipment recorded"), indicator: "green"});
                            await frm.reload_doc();
                        }
                    } finally {
                        button.prop("disabled", false);
                    }
                });
            }
        });
        dialog.show();
    }

    async function shipmentActions(frm, doc, generation) {
        if (doc.docstatus !== 1 || !frappe.model.can_read("EC Shipment")) return;
        const {message: state} = await frappe.call({
            method: "ecommerce_management.booking.overview", args: {invoice: doc.name}
        });
        if (frm.doc !== doc || generation !== frm.__ec_generation || !state) return;
        if (!state.name) {
            frm.dashboard.add_indicator(__("Shipment not booked"), "orange");
            if (state.can_book) frm.add_custom_button(__("Book Shipment"),
                () => book(frm, state.default_courier), __("Ecommerce"));
            return;
        }
        frm.dashboard.add_indicator(__("Courier") + " · " + frappe.utils.escape_html(state.courier), "blue");
        frm.dashboard.add_indicator(__("Delivery") + " · " + frappe.utils.escape_html(state.delivery),
            state.delivery === "Delivered" ? "green" : "blue");
        frm.dashboard.add_indicator(__("COD") + " · " + frappe.utils.escape_html(state.payment),
            state.payment === "Settled" ? "green" : "orange");
        frm.add_custom_button(__("View Shipment"),
            () => frappe.set_route("Form", "EC Shipment", state.name), __("Ecommerce"));
        if (state.can_track) {
            frm.add_custom_button(__("Check PostEx Status"), async () => {
                if (frm.is_dirty()) return frappe.msgprint(__("Save changes first."));
                const result = await frappe.call({
                    method: "ecommerce_management.api.check_status", args: {invoice: doc.name}, freeze: true
                });
                if (result.message) frappe.msgprint(frappe.utils.escape_html(result.message));
                await frm.reload_doc();
            }, __("Ecommerce"));
        }
    }

    async function update(frm) {
        const doc = frm.doc;
        const generation = frm.__ec_generation = (frm.__ec_generation || 0) + 1;
        const {company, customer} = doc;
        const button = __("E-Commerce Details");
        frm.remove_custom_button(button, __("Ecommerce"));
        const possible = company && customer && !doc.is_return && doc.docstatus !== 2;
        const result = possible ? await frappe.call({
            method: "ecommerce_management.api.online_customer", args: {company}
        }) : {};
        if (frm.doc !== doc || generation !== frm.__ec_generation || company !== doc.company || customer !== doc.customer) return;
        const online = possible && result.message === customer;
        frm.toggle_display(fields, Boolean(!online && fields.some(k => doc[k])));
        if (online && fields.every(k => frm.fields_dict[k])) {
            frm.add_custom_button(button, () => details(frm), __("Ecommerce"));
            await shipmentActions(frm, doc, generation);
        }
    }

    frappe.ui.form.on("Sales Invoice", {
        customer: update,
        company: update,
        refresh: update
    });
})();
