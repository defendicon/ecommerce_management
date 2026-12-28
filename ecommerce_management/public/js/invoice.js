(() => {
    const fields = ["order", "buyer", "phone", "cn", "fee", "terms"].map(k => "custom_ec_" + k);
    function details(frm) {
        const inputs = fields.map(fieldname => {
            const {label, fieldtype, options} = frm.fields_dict[fieldname].df;
            return {fieldname, label, fieldtype, options, default: frm.doc[fieldname],
                read_only: frm.doc.docstatus === 1 && fieldname !== "custom_ec_cn"};
        });
        frappe.prompt(inputs, values => {
            const changes = {};
            for (const f of inputs) {
                if (!f.read_only) changes[f.fieldname] = values[f.fieldname] ?? null;
            }
            return frm.set_value(changes);
        }, __("E-Commerce Details"), __("Apply to invoice"));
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
        frm.toggle_display(fields, Boolean(online || fields.some(k => doc[k])));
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
