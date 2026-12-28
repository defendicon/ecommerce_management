frappe.ui.form.on("EC Shipment", {
    setup(frm) {
        frm.set_query("courier", () => ({filters: {enabled: 1}}));
    },
    onload(frm) {
        frm.set_df_property("courier", "read_only", !frm.is_new());
        if (frm.is_new() && !frm.doc.terms) frm.set_value("terms", "Credit");
    },
    refresh(frm) {
        if (frm.is_new() || frm.is_dirty() || !frm.doc.return_received) return;
        frm.add_custom_button(__("Draft Sales Return"), () => frappe.model.open_mapped_doc({
            method: "erpnext.accounts.doctype.sales_invoice.sales_invoice.make_sales_return",
            source_name: frm.doc.invoice
        }));
    }
});

frappe.ui.form.on("EC Shipment", {
    refresh(frm) {
        if (frm.doc.historical_review) {
            frm.disable_save();
            frm.set_intro(__("Historical delivery only. No payment or stock posting."), "blue");
            return;
        }
        if (frm.is_new() || frm.is_dirty() || frm.doc.return_received) return;
        if (!["Accounts Manager", "System Manager"].some(role => frappe.user.has_role(role))) return;
        frm.add_custom_button(__("Verify Delivery Manually"), () => frappe.prompt(
            [{fieldname: "evidence", fieldtype: "Data", label: __("Delivery Evidence Reference"), reqd: 1}],
            async ({ evidence }) => {
                await frappe.call({
                    method: "ecommerce_management.api.verify_delivery",
                    args: {shipment: frm.doc.name, evidence}
                });
                frm.reload_doc();
            }, __("Confirm courier evidence"), __("Mark Delivered")
        ));
    }
});
