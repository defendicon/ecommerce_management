// Shared status badge (see public/css/ecommerce_management.css):
// Delivered green, returns/undelivered red, pending/in-transit amber,
// anything else grey. "Undelivered" is checked before "Delivered".
function ecStatusBadge(status) {
    const text = String(status ?? "");
    if (!text) return "";
    const s = text.toLowerCase();
    const color = s.includes("undelivered") || s.includes("return") ? "red" :
        s.includes("delivered") ? "green" :
        ["pending", "transit", "origin", "booked", "dispatched", "picked",
            "out for delivery", "moved"].some(k => s.includes(k)) ? "amber" : "grey";
    return '<span class="ec-badge ec-badge-' + color + '">' +
        frappe.utils.escape_html(text) + "</span>";
}

async function renderECParcels(frm, dates = {}) {
    const host = frm.fields_dict.parcel_review?.$wrapper;
    if (!host || frm.is_new() || frm.is_dirty()) return;
    const review = frm.doc.name;
    const generation = frm.ec_review_generation = (frm.ec_review_generation || 0) + 1;
    const current = () => frm.doc.name === review && !frm.is_dirty() && generation === frm.ec_review_generation;
    const esc = x => frappe.utils.escape_html(String(x ?? ""));
    host.text(__("Matching statement to invoices…"));
    const {message: data} = await frappe.call({
        method:"ecommerce_management.review_actions.overview", args:{review,...dates}
    });
    if (!current()) return;
    const manager = ["Accounts Manager","System Manager"].some(role=>frappe.user.has_role(role));
    const tabs = [
        ["All Parcels", data.rows], ["Matched", data.rows.filter(r=>r.matched)],
        ["Linked", data.rows.filter(r=>r.linked)],
        ["Needs Review", data.rows.filter(r=>r.needs_review)],
        ["Missing Invoices", data.rows.filter(r=>r.missing)],
        ["Returns", data.rows.filter(r=>r.returned)],
        ["Payment Pending", data.rows.filter(r=>r.pending)],
        ["Excluded Invoices", data.excluded]
    ];
    const panel = $('<div class="ec-ui ec-parcels"></div>').appendTo(host.empty());
    const summary = $('<div class="ec-summary"></div>').appendTo(panel);
    summary.append($("<div>").append($("<strong>").text(data.included+" / "+(data.included+data.excluded.length)+
        " visible submitted invoices in comparison · "+data.start+" – "+data.end)));
    const summaryActions = $('<div class="ec-group"></div>').appendTo(summary);
    $('<button type="button" class="btn btn-sm btn-default">Invoice dates</button>').appendTo(summaryActions)
        .on("click",()=>frappe.prompt([
            {fieldname:"from_date",label:__("From"),fieldtype:"Date",reqd:1,default:data.start},
            {fieldname:"to_date",label:__("To"),fieldtype:"Date",reqd:1,default:data.end}
        ], values=>renderECParcels(frm, values), __("Invoice date range"), __("Compare")));
    const eligible = data.rows.filter(row=>row.bulk_ready);
    if (manager && eligible.length) {
        $('<button type="button" class="btn btn-sm btn-primary"></button>')
            .text(__("Bulk Link")+" ("+eligible.length+")").appendTo(summaryActions).on("click",()=>{
                if (!current()) return frappe.msgprint(__("Refresh before linking."));
                const dialog = new frappe.ui.Dialog({
                    title: __("Bulk Link"), size:"extra-large",
                    fields:[{fieldname:"links",fieldtype:"HTML"}],
                    primary_action_label:__("Review selected"),
                    primary_action() {
                        const chosen = Array.from(box.find("input:checked"), el=>eligible[Number(el.value)]);
                        if (!chosen.length || chosen.length>50) return frappe.msgprint(__("Select 1 to 50 rows."));
                        const selected = chosen.map(r=>({invoice:r.invoices[0],cn:r.cn,booking_date:r.date,cod:r.cod}));
                        const listing = selected.map(r=>esc(r.invoice)+" · "+esc(r.cn)).join("<br>");
                        frappe.confirm(__("Have you verified the original slips? Save full tracking numbers on {0} submitted invoices? No payment or shipment will be created.",[selected.length])+
                            '<div class="ec-ui"><div class="ec-table-wrap"><p>'+listing+"</p></div></div>",async()=>{
                            if (!current()) return frappe.msgprint(__("Refresh before linking."));
                            const {message: linked} = await frappe.call({
                                method:"ecommerce_management.review_actions.bulk_link",freeze:true,
                                args:{review,modified:data.modified,selected:JSON.stringify(selected)}
                            });
                            dialog.hide();
                            frappe.show_alert({message:__("Invoices linked: {0}",[linked.length]),indicator:"green"});
                            await renderECParcels(frm,dates);
                        });
                    }
                });
                const box = dialog.fields_dict.links.$wrapper.addClass("ec-ui");
                const body = eligible.map((r,i)=>'<tr><td><input type="checkbox" aria-label="Select row '+(i+1)+'" value="'+i+'"></td>'+
                    [r.invoices[0],r.buyer,r.phone,r.date,r.cn].map(v=>"<td>"+esc(v)+"</td>").join("")+
                    '<td class="ec-money">'+esc(r.cod)+"</td></tr>");
                box.html('<div class="ec-summary"><p>All eligible matches in this review, regardless of the active tab or search. Check each slip before saving.</p></div>'+
                    '<div class="ec-toolbar"><div class="ec-group">'+
                    '<button type="button" class="btn btn-default btn-sm">Select first 50</button>'+
                    '<button type="button" class="btn btn-default btn-sm">Clear selection</button></div>'+
                    '<span class="ec-selected-count">0 selected</span></div>'+
                    '<div class="ec-table-wrap"><table class="ec-table">'+
                    '<thead><tr><th></th><th>Invoice</th><th>Buyer</th><th>Phone</th><th>Date</th><th>Full CN</th><th class="ec-money">COD</th></tr></thead><tbody>'+
                    body.join("")+"</tbody></table></div>");
                const count = ()=>box.find("span").text(box.find("input:checked").length+" selected");
                box.on("change","input",count);
                box.find("button").eq(0).on("click",()=>{
                    box.find("input").prop("checked",false).slice(0,50).prop("checked",true);
                    count();
                }).text(__("Select first {0}",[Math.min(50,eligible.length)]));
                box.find("button").eq(1).on("click",()=>{box.find("input").prop("checked",false); count();});
                dialog.show();
            });
    }
    const nav = $('<div class="ec-tabs"></div>').appendTo(panel);
    const searchIcon = "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' " +
        "stroke-width='2.4' stroke-linecap='round'><circle cx='11' cy='11' r='7'/>" +
        "<line x1='16.5' y1='16.5' x2='21' y2='21'/></svg>";
    const search = $('<div class="ec-search">' + searchIcon +
        '<input type="search" class="form-control" placeholder="Search buyer, phone, CN or invoice"></div>')
        .appendTo(panel).find("input");
    const note = $('<p class="ec-note"></p>').appendTo(panel);
    const filters = $('<div class="ec-tabs"></div>').appendTo(panel);
    const table = $('<div class="ec-table-wrap"></div>').appendTo(panel);
    const pager = $('<div class="ec-pager"></div>').appendTo(panel);
    let active = 0, offset = 0, page = [], category = "";
    const size = 50;
    function render() {
        const query = search.val().trim().toLowerCase();
        const [label, records] = tabs[active];
        const excluded = label === "Excluded Invoices";
        filters.empty();
        if (label === "Needs Review") {
            const groups = new Map([["",records.length]]);
            for (const row of records) {
                const key = row.review_category || "Other";
                groups.set(key,(groups.get(key)||0)+1);
            }
            for (const [key,n] of groups) {
                $('<button type="button" class="ec-tab"></button>')
                    .text(key||"All exceptions")
                    .append($('<span class="ec-count"></span>').text(n))
                    .toggleClass("active",key===category)
                    .on("click",()=>{category=key;offset=0;render();}).appendTo(filters);
            }
        }
        const subset = category ? records.filter(r=>(r.review_category||"Other")===category) : records;
        const filtered = subset.filter(r=>!query || [r.cn,r.buyer,r.phone,r.invoices,r.invoice,r.reason,r.issue]
            .join(" ").toLowerCase().includes(query));
        page = filtered.slice(offset,offset+size);
        nav.children().each((i,el)=>$(el).toggleClass("active", i===active));
        note.text([
            "Tabs overlap. A matching short CN still needs slip verification.",
            "Matching CN, date and COD. Check short CNs before taking action.",
            "Full tracking number saved on the invoice. This does not confirm courier payment.",
            "One primary reason per parcel. Check the row for additional differences.",
            "Delivered parcels without a matching CN in this range. Check suggestions before creating any invoice.",
            "Courier returns and origin transfers. Confirm physical receipt separately.",
            "Delivered with an open invoice balance. Check differences before collection.",
            "Visible submitted customer invoices outside the comparison filters."
        ][active]);
        if (label === "Payment Pending") {
            const sum = key => (filtered.reduce((n,r)=>n+Math.round(Number(r[key]||0)*100),0)/100)
                .toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
            note.text("Visible ERP outstanding PKR "+sum("balance")+" · Statement COD PKR "+sum("cod")+
                " · Verify the payment voucher before collection.");
        }
        const labels = excluded ? ["Invoice","Date","Reason"] :
            ["Buyer / phone","CN / booked","Invoice / date","PKR","Delivery","Review / balance"];
        const widths = excluded ? [40,25,35] : [17,17,17,13,15,21];
        const body = page.map((r,i)=>{
            const action = manager && r.variance_link ?
                '<button type="button" class="btn btn-default btn-sm mt-1" data-variance="'+i+'">Review PKR 1</button>' :
                manager && r.can_link ?
                '<button type="button" class="btn btn-default btn-sm mt-1" data-link="'+i+'">Link invoice</button>' : "";
            const sub = value => value === "" || value == null ? "" :
                '<div class="ec-muted">'+esc(value)+'</div>';
            const saleLink = (name,j) => '<button type="button" class="btn btn-link p-0 text-left" data-sale="'+i+'" data-idx="'+j+'">'+esc(name)+'</button>';
            const returnInfo = r.returned ? sub(r.received_return ? "Physical receipt recorded" :
                r.shipment ? "Receipt not recorded" : "No shipment on file") : "";
            const shipmentLink = r.shipment ? '<div><button type="button" class="btn btn-default btn-sm mt-1" data-ship="'+i+'">View shipment</button></div>' : "";
            const cells = excluded ? [saleLink(r.invoice,0),esc(r.date),
                r.reason ? '<div class="ec-note">'+esc(r.reason)+"</div>" : ""] : [
                '<span class="ec-title">'+esc(r.buyer)+"</span>"+sub(r.phone),
                esc(r.cn)+sub(r.date),
                (r.invoices.map(saleLink).join("<br>") || "—")+sub(r.invoice_date),
                "COD "+esc(r.cod)+sub(r.total ? "Inv "+r.total : "")+sub("Fee "+r.fee),
                ecStatusBadge(r.status)+sub(r.reason)+returnInfo+shipmentLink,
                (r.issue ? '<div class="ec-note">'+esc(r.issue)+"</div>" : "")+
                    sub(r.balance !== "" && r.balance != null ? "Open PKR "+r.balance : "")+
                    (action ? "<div>"+action+"</div>" : "")
            ];
            return "<tr>"+cells.map((x,j)=>'<td data-label="'+esc(labels[j])+'"'+
                (!excluded && j===3 ? ' class="ec-money"' : "")+">"+x+"</td>").join("")+"</tr>";
        }).join("");
        table.html('<table class="ec-table ec-parcel-table"><colgroup>'+
            widths.map(w=>'<col width="'+w+'%">').join("")+"</colgroup><thead><tr>"+
            labels.map((x,j)=>'<th scope="col"'+(!excluded && j===3 ? ' class="ec-money"' : "")+">"+esc(x)+"</th>").join("")+
            "</tr></thead><tbody>"+body+"</tbody></table>"+
            (page.length ? "" : '<div class="ec-empty">No results in this tab.</div>'));
        pager.empty();
        for (const [label,delta] of [["Previous",-size],["Next",size]]) {
            $('<button type="button" class="btn btn-sm btn-default"></button>').text(label)
                .prop("disabled",offset+delta<0||offset+delta>=filtered.length)
                .on("click",()=>{offset+=delta;render();}).appendTo(pager);
        }
        pager.append($('<span class="ec-pager-count"></span>').text((filtered.length?offset+1:0)+"–"+(offset+page.length)+" / "+filtered.length));
        table.scrollTop(0);
    }
    tabs.forEach(([label,rows],i)=>{
        $('<button type="button" class="ec-tab"></button>').text(label)
            .append($('<span class="ec-count"></span>').text(rows.length))
            .on("click",()=>{active=i;offset=0;category="";render();}).appendTo(nav);
    });
    search.on("input",()=>{offset=0;render();});
    table.on("click","button[data-sale]",function(){
        const row = page[Number(this.dataset.sale)];
        const invoice = row?.invoice || row?.invoices?.[Number(this.dataset.idx)];
        if (invoice && current()) frappe.set_route("Form","Sales Invoice",invoice);
    });
    table.on("click","button[data-ship]",function(){
        const name = page[Number(this.dataset.ship)]?.shipment;
        if (name && current()) frappe.set_route("Form","EC Shipment",name);
    });
    table.on("click","button[data-variance]",function(){
        const row = page[Number(this.dataset.variance)];
        if (!current() || !row?.variance_link || row.invoices.length !== 1) return;
        const invoice = row.invoices[0];
        const info = [invoice,row.buyer,row.cn,row.date,"Invoice PKR "+row.total,
            "COD PKR "+row.cod,"Open PKR "+row.balance].map(esc).join(" · ");
        frappe.prompt([
            {fieldtype:"HTML",fieldname:"details",options:"<p>"+info+"</p>"+
                __("Only the full CN and a review comment will be saved. The difference remains visible.")},
            {fieldtype:"Data",fieldname:"evidence",label:__("Original slip or order reference"),reqd:1},
            {fieldtype:"Check",fieldname:"verified",label:__("I verified the buyer, slip and PKR 1 difference"),reqd:1}
        ],({verified,evidence})=>{
            if (!verified || !evidence?.trim()) return;
            frappe.confirm(__("Link tracking only? Both amounts will stay unchanged.")+"<br>"+info,async()=>{
                if (!current()) return frappe.msgprint(__("Refresh before linking."));
                await frappe.call({method:"ecommerce_management.review_actions.link_difference",freeze:true,
                    args:{review,invoice,cn:row.cn,modified:data.modified,booking_date:row.date,
                          cod:row.cod,total:row.total,evidence}});
                frappe.show_alert({message:__("Tracking linked. Amounts unchanged."),indicator:"green"});
                await renderECParcels(frm,dates);
            });
        }, __("Review PKR 1 difference"), __("Review link"));
    });
    table.on("click","button[data-link]",function(){
        const row = page[Number(this.dataset.link)];
        if (!current() || !row?.can_link) return frappe.msgprint(__("Save and refresh the review."));
        frappe.prompt([{fieldname:"invoice",fieldtype:"Link",options:"Sales Invoice",label:__("Verified invoice"),
            reqd:1,default:row.invoices.length===1?row.invoices[0]:"",
            get_query:()=>({filters:{company:data.company,customer:data.customer,currency:"PKR",is_return:0,docstatus:1,
                posting_date:["between",[frappe.datetime.add_days(row.date,-3),row.date]],grand_total:row.cod}})},
            {fieldtype:"Check",fieldname:"verified",label:__("I checked the original slip and customer"),reqd:1}],
        ({invoice,verified})=>{
            if (!verified) return;
            frappe.confirm(__("Save the full tracking number on this submitted invoice? No shipment or payment will be created.")+
                "<br>"+[invoice,row.cn,row.buyer,row.date,"PKR "+row.cod].map(esc).join(" · "),async()=>{
                    if (!current()) return frappe.msgprint(__("Refresh before linking."));
                    await frappe.call({method:"ecommerce_management.review_actions.link_invoice",freeze:true,
                        args:{review,invoice,cn:row.cn,modified:data.modified,booking_date:row.date,cod:row.cod}});
                    frappe.show_alert({message:__("Invoice linked"),indicator:"green"});
                    await renderECParcels(frm,dates);
                });
        }, __("Link invoice"), __("Review"));
    });
    render();
}

frappe.ui.form.on("EC Booking Review", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (frappe.model.can_read("Sales Invoice") && frappe.model.can_read("EC Shipment")) {
            renderECParcels(frm);
        }
        if (["Accounts Manager", "System Manager"].some(r=>frappe.user.has_role(r))) {
            frm.add_custom_button(__("Apply Statuses to Shipments"), async ()=>{
                if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
                const review = frm.doc.name;
                frappe.confirm(__("Update shipment statuses and charges from this file? " +
                    "Settled and physically returned parcels are never overwritten."), async ()=>{
                    const {message: result} = await frappe.call({
                        method: "ecommerce_management.statement.apply_statuses",
                        args: {review}, freeze: true
                    });
                    const esc = x=>frappe.utils.escape_html(String(x ?? ""));
                    const exceptions = result.exceptions || [];
                    frappe.msgprint(__("Shipments updated: {0}. Exceptions: {1}",
                        [result.updated, exceptions.length]) +
                        (exceptions.length ? "<br>" + exceptions.slice(0, 50)
                            .map(r=>esc(r.cn) + " · " + esc(r.status) + " · " + esc(r.issue))
                            .join("<br>") : ""));
                    await renderECParcels(frm);
                });
            });
            frm.add_custom_button(__("Create Payout Draft"), async ()=>{
                if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
                const review = frm.doc.name;
                frappe.prompt([
                    {fieldname: "payment_id", label: __("Voucher Payment ID (optional)"),
                        fieldtype: "Data",
                        description: __("Leave empty to fill it in on the draft settlement.")},
                    {fieldname: "posting_date", label: __("Payout date"), fieldtype: "Date",
                        reqd: 1, default: frappe.datetime.get_today()}
                ], async values=>{
                    const {message: result} = await frappe.call({
                        method: "ecommerce_management.statement.create_payout_draft",
                        args: {review, ...values}, freeze: true
                    });
                    const esc = x=>frappe.utils.escape_html(String(x ?? ""));
                    const exceptions = result.exceptions || [];
                    frappe.msgprint(__("Draft settlement {0}: {1} collections, gross PKR {2}, " +
                        "expected before cutting PKR {3}. Enter the handwritten cutting " +
                        "and cash received, then submit.",
                        [result.settlement, result.collections, result.gross, result.expected]) +
                        (exceptions.length ? "<br>" + exceptions.slice(0, 50)
                            .map(r=>esc(r.cn) + " · " + esc(r.issue)).join("<br>") : ""));
                    frappe.set_route("Form", "EC Settlement", result.settlement);
                }, __("Weekly payout"), __("Create draft"));
            });
            frm.add_custom_button(__("Match Deliveries"), async ()=>{
                if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
                const review = frm.doc.name;
                const method = "ecommerce_management.bulk_actions.deliveries";
                const {message: rows} = await frappe.call({method,args:{review},freeze:true});
                const esc = x=>frappe.utils.escape_html(String(x));
                const ready = rows.filter(r=>!r.issue);
                const dialog = new frappe.ui.Dialog({
                    title: __("Match Deliveries"), size:"extra-large",
                    fields:[{fieldname:"results",fieldtype:"HTML"}],
                    primary_action_label: ready.length ? __("Review selected") : __("Close"),
                    primary_action() {
                        if (!ready.length) return dialog.hide();
                        const selected = Array.from(box.find("input:checked"),el=>rows[Number(el.value)]);
                        if (!selected.length || selected.length>50) return frappe.msgprint(__("Select 1 to 50 rows."));
                        frappe.confirm(__("Confirm {0} deliveries from this file? No payment or stock change.",[selected.length]),async ()=>{
                            await frappe.call({method,args:{review,confirmed:JSON.stringify(selected)},freeze:true});
                            dialog.hide();
                            frappe.show_alert({message:__("Deliveries verified"),indicator:"green"});
                            frm.reload_doc();
                        });
                    }
                });
                const box = dialog.fields_dict.results.$wrapper.addClass("ec-ui");
                const body = rows.map((r,i)=>"<tr><td>"+(r.issue?"":"<input type='checkbox' value='"+i+"'>")+
                    "</td><td>"+esc(r.cn)+"</td><td>"+esc(r.invoice)+
                    "</td><td class='ec-money'>"+esc(r.cod)+"</td><td class='ec-money'>"+esc(r.fee)+
                    "</td><td>"+ecStatusBadge(r.status)+"</td><td>"+
                    (r.issue ? "<div class='ec-note'>"+esc(r.issue)+"</div>" :
                        "<span class='ec-badge ec-badge-green'>"+esc(__("Ready"))+"</span>")+
                    "</td></tr>");
                box.html("<div class='ec-summary'><p><strong>"+ready.length+" / "+rows.length+" eligible</strong></p></div>"+
                    "<div class='ec-toolbar'><div class='ec-group'>"+
                    "<button type='button' class='btn btn-default btn-sm'>Select first 50 eligible</button></div></div>"+
                    "<div class='ec-table-wrap'><table class='ec-table'><thead><tr><th></th><th>CN</th>"+
                    "<th>Invoice</th><th class='ec-money'>COD</th><th class='ec-money'>Fee</th><th>Status</th><th>Review</th></tr></thead><tbody>"+
                    body.join("")+"</tbody></table></div>");
                box.find("button").on("click",()=>box.find("input").prop("checked",false).slice(0,50).prop("checked",true));
                dialog.show();
            });
            frm.add_custom_button(__("Historical Clearance"), () => {
                if (frm.is_dirty()) return frappe.msgprint(__("Save the review first."));
                openHistoricalClearance(frm);
            });
        }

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
                            '<div class="ec-ui"><div class="ec-table-wrap"><p>' + listing + "</p></div></div>", async () => {
                            if (frm.doc.name !== review || frm.is_dirty()) return frappe.msgprint(__("Reopen the comparison."));
                            const selected = selection.map(({invoice, cn, date, cod, fee}) => ({invoice,cn,date,cod,fee}));
                            const {message: imported} = await frappe.call({
                                method: prefix + "archive_selected",
                                args: {...dates, review, selected: JSON.stringify(selected)}, freeze:true
                            });
                            dialog.hide();
                            renderECParcels(frm);
                            frappe.msgprint(__("Archived {0} shipments. Run comparison again to see remaining matches.", [imported]));
                        });
                    }
                });
                const wrapper = dialog.fields_dict.results.$wrapper.addClass("ec-ui");
                const body = rows.map((r,i) => "<tr><td>" + (enabled && !r.issue && !r.open_balance ?
                    '<input type="checkbox" aria-label="Select row ' + (i+1) + '" value="' + i + '">' : "") +
                    "</td><td>" + escape(r.invoice) + "</td><td>" + escape(r.date) +
                    "</td><td class='ec-money'>" + escape(r.total) + "</td><td>" + escape(r.reference) +
                    "</td><td>" + escape(r.cn) + "</td><td>" + escape(r.booked) +
                    "</td><td class='ec-money'>" + escape(r.cod) + "</td><td class='ec-money'>" + escape(r.fee) +
                    "</td><td>" + ecStatusBadge(r.status) + "</td><td>" +
                    (r.issue ? "<div class='ec-note'>" + escape(r.issue) + "</div>" :
                        r.open_balance ? "<span class='ec-badge ec-badge-amber'>Match · balance open</span>" :
                        "<span class='ec-badge ec-badge-green'>Match</span>") +
                    "</td><td>" + (r.suggestions.length ?
                        "<div class='ec-muted'>" + escape(r.suggestions.join(", ")) + "</div>" : "") +
                    "</td></tr>");
                wrapper.html(
                    "<div class='ec-summary'><div><p>" +
                    escape(dates.from_date)+" – "+escape(dates.to_date)+" · "+rows.length+" invoices<br><b>" + (rows.length-count) + " matched · " + count + " for review or already linked</b></p>" +
                    "<p class='ec-note'>Check original slips. Archive only fully reconciled history. Exclude pending collections and charges.</p></div></div>" +
                    "<div class='ec-table-wrap'><table class='ec-table'>" +
                    "<thead><tr><th></th><th>Invoice</th><th>Date</th><th class='ec-money'>PKR</th><th>Invoice CN</th><th>PostEx CN</th>" +
                    "<th>Booked</th><th class='ec-money'>COD</th><th class='ec-money'>Fee</th><th>Status</th><th>Review</th><th>Possible CNs</th></tr></thead><tbody>" +
                    body.join("") + "</tbody></table></div>");
                dialog.show();
            }, __("Compare submitted online invoices"), __("Preview"));
        });
    }
});

function openHistoricalClearance(frm) {
    const review = frm.doc.name;
    const esc = x => frappe.utils.escape_html(String(x ?? ""));
    const money = x => "PKR " + Number(x || 0).toLocaleString("en-US",
        {minimumFractionDigits: 2, maximumFractionDigits: 2});
    let lastArgs = null, lastCsv = "";
    const currentArgs = () => {
        const values = dialog.get_values(true) || {};
        return {review, cleared_cns: values.cleared_cns || "",
                cutover_date: values.cutover_date || ""};
    };
    const errorText = error => {
        try {
            const messages = JSON.parse(error?._server_messages || "[]");
            const first = messages.length ? JSON.parse(messages[0]) : null;
            if (first?.message) return first.message;
        } catch (e) { /* fall through to generic text */ }
        return error?.message || __("Something went wrong. Check the browser console and Error Log.");
    };
    const dialog = new frappe.ui.Dialog({
        title: __("Historical Clearance — past parcels and cutover"),
        size: "extra-large",
        fields: [
            {fieldname: "intro", fieldtype: "HTML", options:
                "<div class='ec-ui'><div class='ec-summary'><p>" +
                __("Paste the CNs from your payout slips. Every parcel in this file is " +
                "classified as cleared or still open, so the past can be closed and new " +
                "orders start clean from the cutover date. Nothing is posted to accounts " +
                "or stock.") + "</p></div></div>"},
            {fieldname: "cutover_date", label: __("Cutover date"), fieldtype: "Date",
                default: frm.doc.cutover_date || frappe.datetime.get_today(),
                description: __("Parcels booked after this date belong to the new process.")},
            {fieldname: "cleared_cns", label: __("Cleared CNs from payout slips"),
                fieldtype: "Long Text", default: frm.doc.cleared_cns || "",
                description: __("One full CN per line. Commas and spaces also work. " +
                    "A listed CN means the courier paid that parcel; its delivery " +
                    "charges count as cleared too.")},
            {fieldname: "results", fieldtype: "HTML"}
        ],
        primary_action_label: __("Run clearance"),
        async primary_action(values) {
            const button = dialog.get_primary_btn();
            const label = button.text();
            button.prop("disabled", true).text(__("Running…"));
            try {
                if (frm.doc.name !== review || frm.is_dirty()) {
                    throw new Error(__("Save and reopen the review."));
                }
                lastArgs = {review, cleared_cns: values.cleared_cns || "",
                            cutover_date: values.cutover_date || ""};
                const {message: result} = await frappe.call({
                    method: "ecommerce_management.clearance.run_clearance",
                    args: lastArgs, freeze: true
                });
                lastCsv = result.csv || "";
                render(result);
                frappe.show_alert({message: __("Clearance finished"), indicator: "green"});
            } catch (error) {
                box.html("<div class='ec-summary'><p><strong>" + esc(__("Clearance failed")) +
                    "</strong><br>" + esc(errorText(error)) + "</p></div>");
                frappe.msgprint({title: __("Clearance failed"),
                    message: esc(errorText(error)), indicator: "red"});
            } finally {
                button.prop("disabled", false).text(label);
            }
        }
    });
    const box = dialog.fields_dict.results.$wrapper.addClass("ec-ui");
    function render(result) {
        const totals = result.totals || {};
        const classRows = Object.keys(result.labels || {}).map(klass =>
            "<tr><td>" + esc(result.labels[klass]) + "</td><td class='ec-money'>" +
            esc(result.counts[klass] || 0) + "</td></tr>").join("");
        const totalRows = [
            [__("COD cleared on slips"), totals.cod_cleared],
            [__("COD still to receive (delivered, not cleared)"), totals.cod_open],
            [__("Delivery charges, total"), totals.charges_total],
            [__("Delivery charges cleared"), totals.charges_cleared],
            [__("Delivery charges still open"), totals.charges_open],
            [__("Return charges still open"), totals.return_charges_open]
        ].concat(totals.withholding_income_estimate ?
            [[__("Withholding estimate on cleared COD (income, info only)"),
              totals.withholding_income_estimate],
             [__("Withholding estimate on cleared COD (sales, info only)"),
              totals.withholding_sales_estimate]] : [])
            .map(([label, value]) => "<tr><td>" + esc(label) +
                "</td><td class='ec-money'>" + esc(money(value)) + "</td></tr>").join("");
        const openList = (title, cns) => cns && cns.length ?
            "<div class='ec-section-title'>" + esc(title) + " (" + cns.length + ")</div>" +
            "<p>" + cns.map(esc).join(", ") + "</p>" : "";
        box.html(
            "<div class='ec-cards'>" +
            "<div class='ec-card'><div class='ec-section-title'>" + __("Parcels by class") + "</div>" +
            "<table class='ec-table'><tbody>" + classRows + "</tbody></table></div>" +
            "<div class='ec-card'><div class='ec-section-title'>" + __("Open balances for cutover") + "</div>" +
            "<table class='ec-table'><tbody>" + totalRows + "</tbody></table></div></div>" +
            openList(__("Delivered, COD not yet cleared"), result.open_cns?.delivered_not_cleared) +
            openList(__("Returns, charges still open"), result.open_cns?.return_charges_open) +
            openList(__("Slip CNs not in this file"), result.unknown_cleared_cns) +
            "<p class='ec-note'>" + __("Summary saved on this review. Re-running updates it. " +
                "Parcels without an ERP invoice are recorded in this result and the CSV only — " +
                "no ERP document is created for them.") + "</p>" +
            "<div class='ec-toolbar'><div class='ec-group'>" +
            "<button type='button' class='btn btn-default btn-sm ec-clearance-csv'>" +
            __("Download CSV") + "</button>" +
            "<button type='button' class='btn btn-primary btn-sm ec-clearance-archive'>" +
            __("Archive cleared parcels") + "</button></div></div>" +
            "<div class='ec-clearance-status' aria-live='polite'></div>");
        const status = (html) => box.find(".ec-clearance-status")
            .html("<div class='ec-summary'><p>" + html + "</p></div>");
        box.find(".ec-clearance-csv").on("click", function () {
            const button = $(this), label = button.text();
            button.prop("disabled", true).text(__("Preparing CSV…"));
            try {
                if (!lastCsv) throw new Error(__("Run clearance first, then download the CSV."));
                const url = URL.createObjectURL(new Blob([lastCsv], {type: "text/csv"}));
                const link = document.createElement("a");
                link.href = url;
                link.download = "historical-clearance-" + review + ".csv";
                document.body.appendChild(link);
                link.click();
                link.remove();
                // Revoking immediately can cancel the download in some browsers.
                setTimeout(() => URL.revokeObjectURL(url), 4000);
                status(esc(__("CSV download started. If nothing downloaded, allow downloads for this site and try again.")));
                frappe.show_alert({message: __("CSV download started"), indicator: "green"});
            } catch (error) {
                status("<strong>" + esc(__("CSV download failed")) + "</strong><br>" +
                    esc(errorText(error)));
            } finally {
                button.prop("disabled", false).text(label);
            }
        });
        box.find(".ec-clearance-archive").on("click", function () {
            const button = $(this), label = button.text();
            // Inline two-step confirm inside this dialog: a separate confirm
            // modal can open behind the extra-large clearance dialog and
            // look like the button did nothing.
            if (!button.data("confirming")) {
                button.data("confirming", true)
                    .text(__("Click again to confirm archive"));
                status(esc(__("Archive cleared delivered parcels as locked historical " +
                    "shipments? Only parcels with a matched, fully paid invoice are " +
                    "archived. Parcels without an invoice stay in the clearance " +
                    "result only. No accounting, stock or settlement effect. " +
                    "Safe to re-run. Click the button again to confirm.")));
                setTimeout(() => {
                    if (button.data("confirming")) {
                        button.data("confirming", false).text(label);
                    }
                }, 15000);
                return;
            }
            button.data("confirming", false)
                .prop("disabled", true).text(__("Archiving…"));
            status(esc(__("Archiving cleared parcels…")));
            (async () => {
                try {
                    // Rebuild from the dialog fields so archiving also works
                    // when the result came from a saved summary.
                    lastArgs = currentArgs();
                    const {message: outcome} = await frappe.call({
                        method: "ecommerce_management.clearance.archive_cleared",
                        args: lastArgs, freeze: true
                    });
                    const lines = Object.entries(outcome.counts || {})
                        .map(([key, n]) => esc(key) + ": " + esc(n)).join("<br>");
                    status("<strong>" + esc(__("Archive finished.")) + "</strong><br>" +
                        (lines || esc(__("No cleared parcels to archive."))));
                    frappe.show_alert({message: __("Archive finished"), indicator: "green"});
                    frm.reload_doc();
                } catch (error) {
                    status("<strong>" + esc(__("Archive failed")) + "</strong><br>" +
                        esc(errorText(error)));
                    frappe.msgprint({title: __("Archive failed"),
                        message: esc(errorText(error)), indicator: "red"});
                } finally {
                    button.prop("disabled", false).text(label);
                }
            })();
        });
    }
    dialog.show();
}
