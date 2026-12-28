frappe.ui.form.on("EC Booking Review", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Compare Historical Invoices"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
            const review = frm.doc.name;
            const prefix = "ecommerce_management.ecommerce_management.doctype.ec_booking_review.ec_booking_review.";
            frappe.prompt([
                {fieldname:"from_date", label:__("Invoice date from"), fieldtype:"Date", reqd:1},
                {fieldname:"to_date", label:__("Invoice date to"), fieldtype:"Date", reqd:1}
            ], async dates => {
                const {message: rows} = await frappe.call({
                    method: prefix + "historical_preview", args: {...dates, review}, freeze: true
                });
                const escape = x => frappe.utils.escape_html(String(x ?? ""));
                const count = rows.filter(r => r.issue).length;
                const manager = ["Accounts Manager", "System Manager"].some(role => frappe.user.has_role(role));
                const enabled = manager && rows.some(r => !r.issue && !r.open_balance) && frappe.model.can_create("EC Shipment");
                const dialog = new frappe.ui.Dialog({title:__("Historical invoice comparison"), size:"extra-large",
                    fields:[{fieldname:"results", fieldtype:"HTML"}],
                    primary_action_label: enabled ? __("Review selected") : __("Close"),
                    primary_action() {
                        if (!enabled) return dialog.hide();
                        const selection = Array.from(wrapper.find("input:checked"), el => rows[Number(el.value)]);
                        if (!selection.length || selection.length > 100) {
                            return frappe.msgprint(__("Select 1 to 100 verified matches."));
                        }
                        const listing = selection.map(row => escape(row.invoice) + " · " + escape(row.cn)).join("<br>");
                        frappe.confirm(__("Create {0} locked historical shipment records? They will occupy the invoice and CN. No payment, stock or expense entries will be made.", [selection.length]) +
                            "<div style='max-height:35vh;overflow:auto'>" + listing + "</div>", async () => {
                            if (frm.doc.name !== review || frm.is_dirty()) return frappe.msgprint(__("Reopen the comparison."));
                            const selected = selection.map(({invoice, cn, date, cod, fee}) => ({invoice,cn,date,cod,fee}));
                            const {message: imported} = await frappe.call({
                                method: prefix + "archive_selected",
                                args: {...dates, review, selected: JSON.stringify(selected)}, freeze:true
                            });
                            dialog.hide();
                            frappe.msgprint(__("Archived {0} shipments. Run comparison again to see remaining matches.", [imported]));
                        });
                    }
                });
                const wrapper = dialog.fields_dict.results.$wrapper;
                const body = rows.map((r,i) => "<tr><td>" + (enabled && !r.issue && !r.open_balance ?
                    '<input type="checkbox" aria-label="Select row ' + (i+1) + '" value="' + i + '">' : "") +
                    "</td>" + [r.invoice, r.date, r.total, r.reference, r.cn, r.booked, r.cod, r.fee,
                    r.status, r.issue || (r.open_balance ? "Match · balance open" : "Match"), r.suggestions.join(", ")]
                    .map(v => "<td>" + escape(v) + "</td>").join("") + "</tr>");
                wrapper.html(
                    "<b>" + (rows.length-count) + " matched · " + count + " for review or already linked</b>" +
                    "<p>Check original slips. Archive only fully reconciled history. Exclude pending collections and charges.</p>" +
                    "<div class='table-responsive' style='max-height:55vh'><table class='table table-bordered'>" +
                    "<thead><tr><th></th><th>Invoice</th><th>Date</th><th>PKR</th><th>Invoice CN</th><th>PostEx CN</th>" +
                    "<th>Booked</th><th>COD</th><th>Fee</th><th>Status</th><th>Review</th><th>Possible CNs</th></tr></thead><tbody>" +
                    body.join("") + "</tbody></table></div>");
                dialog.show();
            }, __("Compare submitted online invoices"), __("Preview"));
        });
    }
});
