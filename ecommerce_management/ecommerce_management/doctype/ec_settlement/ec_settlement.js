frappe.ui.form.on("EC Settlement", {
    async courier(frm) {
        const doc = frm.doc;
        if (doc.docstatus !== 0) return;
        const courier = doc.courier;
        await frm.set_value({calculate_tax:0, income_rate:0, sales_rate:0});
        if (!courier) return;
        const {message} = await frappe.db.get_value("EC Courier", courier,
            ["calculate_tax", "income_rate", "sales_rate"]);
        // Copy this courier's own withholding settings exactly, including
        // 0% rates and calculate_tax off (amounts then stay manual). The
        // user may still override the rates on this settlement.
        if (message && frm.doc === doc && doc.courier === courier) {
            await frm.set_value({
                calculate_tax: message.calculate_tax ? 1 : 0,
                income_rate: message.income_rate || 0,
                sales_rate: message.sales_rate || 0});
        }
    },
    async onload(frm) {
        const doc = frm.doc;
        if (!frm.is_new() || doc.courier || !frappe.model.can_read("EC Settings")) return;
        const value = await frappe.db.get_single_value("EC Settings", "default_courier");
        if (frm.doc === doc && !doc.courier && value) await frm.set_value("courier", value);
    },
    setup(frm) {
        for (const table of ["collections", "cuttings"]) {
            frm.set_query("shipment", table, () => ({filters: {courier: frm.doc.courier || "",
                terms: table === "cuttings" ? "Credit" : ["!=", "Historical"]}}));
        }
    },
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;
        frm.add_custom_button(__("Paste or Scan CNs"), () => {
            const courier = frm.doc.courier;
            if (!courier) return frappe.msgprint(__("Choose a courier first."));
            const date = frm.doc.posting_date;
            const doc = frm.doc;
            if (!date) return frappe.msgprint(__("Choose a posting date first."));
            frappe.prompt(
                [{fieldname: "numbers", label: __("One tracking number per line, up to 200"),
                    fieldtype: "Small Text", reqd: 1}],
                async ({numbers}) => {
                    const {message: rows} = await frappe.call({
                        method: "ecommerce_management.api.scan_preview",
                        args: {numbers, courier, posting_date: date}, freeze: true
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
                            if (frm.doc !== doc || doc.courier !== courier || doc.posting_date !== date || doc.docstatus !== 0) {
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
                    const body = rows.map(r => "<tr><td>" + safe(r.shipment) + "</td><td>" +
                        safe(r.invoice) + "</td><td>" + safe(r.buyer) +
                        "</td><td class='ec-money'>" + safe(r.amount) + "</td><td>" +
                        (r.issue
                            ? "<span class='ec-badge ec-badge-red'>" + safe(r.issue) + "</span>"
                            : "<span class='ec-badge ec-badge-green'>" + __("Eligible") + "</span>") +
                        "</td></tr>");
                    review.fields_dict.preview.$wrapper.html(
                        "<div class='ec-ui'><div class='ec-summary'><div>" +
                        "<div class='ec-title'>" + valid.length + " / " + rows.length + " " +
                        __("eligible") + "</div>" +
                        "<p class='ec-note'>" + __("Only eligible rows are added to the voucher.") +
                        "</p></div>" +
                        "<div class='ec-money'><div class='ec-muted'>" + __("Eligible COD") +
                        "</div><div class='ec-title'>PKR " + total.toFixed(2) + "</div></div></div>" +
                        (rows.length
                            ? "<div class='ec-table-wrap'><table class='ec-table'><thead><tr>" +
                              "<th>CN</th><th>Invoice</th><th>Buyer</th>" +
                              "<th class='ec-money'>COD</th><th>Review</th></tr></thead><tbody>" +
                              body.join("") + "</tbody></table></div>"
                            : "<div class='ec-empty'>" + __("No parcels found.") + "</div>") +
                        "</div>");
                    review.show();
                }, __("Collect delivered COD"), __("Preview")
            );
        });
    }
});
