frappe.ui.form.on("EC Settlement", {
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;
        frm.add_custom_button(__("Paste or Scan CNs"), () => {
            const date = frm.doc.posting_date;
            const doc = frm.doc;
            if (!date) return frappe.msgprint(__("Choose a posting date first."));
            frappe.prompt(
                [{fieldname: "numbers", label: __("One tracking number per line, up to 200"),
                    fieldtype: "Small Text", reqd: 1}],
                async ({numbers}) => {
                    const {message: rows} = await frappe.call({
                        method: "ecommerce_management.api.scan_preview",
                        args: {numbers, posting_date: date}, freeze: true
                    });
                    const existing = new Set((doc.collections || []).map(r => r.shipment));
                    const safe = x => frappe.utils.escape_html(String(x ?? ""));
                    for (const row of rows) {
                        if (existing.has(row.shipment)) row.issue = __("Already in voucher");
                    }
                    const valid = rows.filter(r => !r.issue);
                    const total = valid.reduce((sum, r) => sum + Math.round(r.amount * 100), 0) / 100;
                    const review = new frappe.ui.Dialog({
                        title: __("COD review"), size: "large",
                        fields: [{fieldtype: "HTML", fieldname: "preview"}],
                        primary_action_label: valid.length ? __("Add eligible rows") : __("Close"),
                        primary_action() {
                            if (frm.doc !== doc || doc.posting_date !== date || doc.docstatus !== 0) {
                                review.hide();
                                return frappe.msgprint(__("Voucher changed. Scan again."));
                            }
                            const used = new Set((doc.collections || []).map(r => r.shipment));
                            for (const {shipment, invoice, amount} of valid) {
                                if (used.has(shipment)) continue;
                                frm.add_child("collections", {shipment, invoice, amount});
                                used.add(shipment);
                            }
                            frm.refresh_field("collections");
                            review.hide();
                        }
                    });
                    const body = rows.map(r => "<tr>" + [r.shipment, r.invoice, r.buyer,
                        r.amount, r.issue || __("Eligible")].map(v => "<td>" + safe(v) + "</td>").join("") + "</tr>");
                    review.fields_dict.preview.$wrapper.html(
                        "<p>" + valid.length + " / " + rows.length + " eligible · PKR " + total.toFixed(2) +
                        "</p><div class='table-responsive'><table class='table table-bordered'><thead><tr>" +
                        "<th>CN</th><th>Invoice</th><th>Buyer</th><th>COD</th><th>Review</th></tr></thead><tbody>" +
                        body.join("") + "</tbody></table></div>");
                    review.show();
                }, __("Collect delivered COD"), __("Preview")
            );
        });
    }
});
