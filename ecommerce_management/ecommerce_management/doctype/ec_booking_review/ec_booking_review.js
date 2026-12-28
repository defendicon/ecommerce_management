frappe.ui.form.on("EC Booking Review", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Compare Historical Invoices"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
            frappe.prompt([
                {fieldname:"from_date", label:__("Invoice date from"), fieldtype:"Date", reqd:1},
                {fieldname:"to_date", label:__("Invoice date to"), fieldtype:"Date", reqd:1}
            ], async dates => {
                const {message: rows} = await frappe.call({
                    method: "ecommerce_management.ecommerce_management.doctype.ec_booking_review.ec_booking_review.historical_preview",
                    args: {...dates, review: frm.doc.name}, freeze: true
                });
                const escape = x => frappe.utils.escape_html(String(x ?? ""));
                const count = rows.filter(r => r.issue).length;
                const dialog = new frappe.ui.Dialog({title:__("Historical invoice comparison"), size:"extra-large",
                    fields:[{fieldname:"results", fieldtype:"HTML"}]});
                const body = rows.map(r => "<tr>" + [r.invoice, r.date, r.total, r.reference,
                    r.cn, r.booked, r.cod, r.status, r.issue || "Match", r.suggestions.join(", ")]
                    .map(v => "<td>" + escape(v) + "</td>").join("") + "</tr>");
                dialog.fields_dict.results.$wrapper.html(
                    "<b>" + (rows.length-count) + " matched · " + count + " for review</b>" +
                    "<p>Selected invoices only. Suggestions use date and amount. Verify against slips. No records changed.</p>" +
                    "<div class='table-responsive' style='max-height:55vh'><table class='table table-bordered'>" +
                    "<thead><tr><th>Invoice</th><th>Date</th><th>PKR</th><th>Invoice CN</th><th>PostEx CN</th>" +
                    "<th>Booked</th><th>COD</th><th>Status</th><th>Review</th><th>Possible CNs</th></tr></thead><tbody>" +
                    body.join("") + "</tbody></table></div>");
                dialog.show();
            }, __("Compare submitted online invoices"), __("Preview"));
        });
    }
});
