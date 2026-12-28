frappe.ui.form.on("Sales Invoice", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1 || frm.doc.is_return || !frm.doc.custom_ec_cn) return;
        frm.add_custom_button(__("New EC Shipment"), () => frappe.new_doc("EC Shipment", {
            invoice: frm.doc.name, tracking: frm.doc.custom_ec_cn, terms: frm.doc.custom_ec_terms,
            fee: frm.doc.custom_ec_fee, cod: frm.doc.outstanding_amount
        }));
        frm.add_custom_button(__("Check PostEx Status"), async () => {
            const result = await frappe.call({
                method: "ecommerce_management.api.check_status",
                args: {invoice: frm.doc.name},
                freeze: true
            });
            if (result.message) frappe.msgprint(frappe.utils.escape_html(result.message));
        });
    }
});
