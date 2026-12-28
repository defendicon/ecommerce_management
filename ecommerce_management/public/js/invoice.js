(() => {
    const fields = ["order", "buyer", "phone", "cn", "fee", "terms"].map(k => "custom_ec_" + k);
    async function showHistory(phone) {
        if (!phone) return frappe.msgprint(__("Enter the buyer's mobile number first."));
        const {message: rows} = await frappe.call({
            method: "ecommerce_management.api.buyer_history", args: {phone}, freeze: true
        });
        if (!rows.length) return frappe.msgprint(__("No matching submitted invoices visible."));
        const safe = x => frappe.utils.escape_html(String(x ?? "—"));
        const body = rows.map(r => "<tr>" + [r.posting_date, r.name, r.custom_ec_order,
            r.custom_ec_cn, r.delivery, r.grand_total, r.outstanding_amount]
            .map(v => "<td>" + safe(v) + "</td>").join("") + "</tr>");
        const panel = new frappe.ui.Dialog({title: __("Buyer History"), size: "extra-large",
            fields: [{fieldtype: "HTML", fieldname: "results"}]});
        panel.fields_dict.results.$wrapper.html("<p>Latest " + rows.length +
            " matching submitted invoices (up to 50) · PKR</p><div class='table-responsive'>" +
            "<table class='table table-bordered'><thead><tr><th>Date</th><th>Invoice</th>" +
            "<th>Order</th><th>Tracking</th><th>Delivery</th><th>Total</th><th>Outstanding</th>" +
            "</tr></thead><tbody>" + body.join("") + "</tbody></table></div>");
        panel.show();
    }

    function details(frm) {
        const doc = frm.doc;
        const customer = doc.customer;
        const inputs = fields.map(fieldname => {
            const {label, fieldtype, options} = frm.fields_dict[fieldname].df;
            return {fieldname, label, fieldtype, options, default: doc[fieldname],
                read_only: doc.docstatus === 1 && fieldname !== "custom_ec_cn"};
        });
        const dialog = new frappe.ui.Dialog({
            title: __("E-Commerce Details"), size: "large",
            fields: [...inputs.slice(0, 3), {fieldtype: "Column Break"}, ...inputs.slice(3)],
            secondary_action_label: __("Buyer History"),
            secondary_action: () => showHistory(dialog.get_value("custom_ec_phone")),
            primary_action_label: __("Apply to invoice"),
            async primary_action(values) {
                if (frm.doc !== doc || doc.customer !== customer) return dialog.hide();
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

    async function update(frm) {
        const doc = frm.doc;
        const {company, customer} = doc;
        const button = __("E-Commerce Details");
        frm.remove_custom_button(button);
        const possible = company && customer && !doc.is_return && doc.docstatus !== 2;
        const result = possible ? await frappe.call({
            method: "ecommerce_management.api.online_customer", args: {company}
        }) : {};
        if (frm.doc !== doc || company !== doc.company || customer !== doc.customer) return;
        const online = possible && result.message === customer;
        frm.toggle_display(fields, Boolean(!online && fields.some(k => doc[k])));
        if (online && fields.every(k => frm.fields_dict[k])) {
            frm.add_custom_button(button, () => details(frm));
        }
    }

    frappe.ui.form.on("Sales Invoice", {
        customer: update,
        company: update,
        refresh(frm) {
            update(frm);
            if (frm.doc.docstatus !== 1 || frm.doc.is_return || !frm.doc.custom_ec_cn) return;
            frm.add_custom_button(__("New EC Shipment"), () => frappe.new_doc("EC Shipment", {
                invoice: frm.doc.name, tracking: frm.doc.custom_ec_cn, terms: frm.doc.custom_ec_terms,
                fee: frm.doc.custom_ec_fee, cod: frm.doc.outstanding_amount
            }));
            frm.add_custom_button(__("Check PostEx Status"), async () => {
                const result = await frappe.call({
                    method: "ecommerce_management.api.check_status",
                    args: {invoice: frm.doc.name}, freeze: true
                });
                if (result.message) frappe.msgprint(frappe.utils.escape_html(result.message));
            });
        }
    });
})();
