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
    const panel = $('<div class="ec-parcels"></div>').appendTo(host.empty());
    panel.append($(`<style>
        .ec-parcels {container-type:inline-size; min-width:0; max-width:100%}
        .ec-parcels .ec-parcel-table {table-layout:fixed; width:100%; min-width:0; margin:0; font-size:13px}
        .ec-parcels .ec-parcel-table :is(th,td) {padding:8px 6px; white-space:normal; overflow-wrap:anywhere; vertical-align:top}
        .ec-parcels .ec-parcel-table th {position:sticky; top:0; background:var(--card-bg); z-index:1}
        .ec-parcels .ec-parcel-table button {max-width:100%; white-space:normal; height:auto}
        .ec-parcels .ec-parcel-table .small {font-size:12px; margin-top:2px}
        @container (max-width:820px) {
            .ec-parcels .ec-parcel-table, .ec-parcels .ec-parcel-table tbody {display:block; border:0}
            .ec-parcels .ec-parcel-table thead {display:none}
            .ec-parcels .ec-parcel-table tr {display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); border:1px solid var(--border-color); margin-bottom:8px; border-radius:8px}
            .ec-parcels .ec-parcel-table td {display:block; border:0; min-width:0}
            .ec-parcels .ec-parcel-table td:before {content:attr(data-label); display:block; font-weight:600; font-size:12px; margin-bottom:3px}
        }
        @container (max-width:560px) {
            .ec-parcels .ec-parcel-table tr {grid-template-columns:repeat(2,minmax(0,1fr))}
        }
    </style>`));
    const summary = $('<div class="mb-2"></div>').appendTo(panel);
    summary.append($("<strong>").text(data.included+" / "+(data.included+data.excluded.length)+
        " visible submitted invoices in comparison · "+data.start+" – "+data.end+" "));
    $('<button type="button" class="btn btn-xs btn-default">Invoice dates</button>').appendTo(summary)
        .on("click",()=>frappe.prompt([
            {fieldname:"from_date",label:__("From"),fieldtype:"Date",reqd:1,default:data.start},
            {fieldname:"to_date",label:__("To"),fieldtype:"Date",reqd:1,default:data.end}
        ], values=>renderECParcels(frm, values), __("Invoice date range"), __("Compare")));
    const eligible = data.rows.filter(row=>row.bulk_ready);
    if (manager && eligible.length) {
        $('<button type="button" class="btn btn-sm btn-primary ml-2"></button>')
            .text(__("Bulk Link")+" ("+eligible.length+")").appendTo(summary).on("click",()=>{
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
                            "<div style='overflow:auto;max-height:35vh'>"+listing+"</div>",async()=>{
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
                const box = dialog.fields_dict.links.$wrapper;
                const body = eligible.map((r,i)=>'<tr><td><input type="checkbox" aria-label="Select row '+(i+1)+'" value="'+i+'"></td>'+
                    [r.invoices[0],r.buyer,r.phone,r.date,r.cn,r.cod].map(v=>"<td>"+esc(v)+"</td>").join("")+"</tr>");
                box.html("<p>All eligible matches in this review, regardless of the active tab or search. Check each slip before saving.</p>"+
                    '<button type="button" class="btn btn-default btn-xs">Select first 50</button> '+
                    '<button type="button" class="btn btn-default btn-xs">Clear selection</button> '+
                    '<span>0 selected</span><div style="max-height:50vh;overflow:auto"><table class="table table-bordered">'+
                    "<thead><tr><th></th><th>Invoice</th><th>Buyer</th><th>Phone</th><th>Date</th><th>Full CN</th><th>COD</th></tr></thead><tbody>"+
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
    const nav = $('<div class="mb-2" style="display:flex;gap:5px;flex-wrap:wrap"></div>').appendTo(panel);
    const search = $('<input type="search" class="form-control mb-2" placeholder="Search buyer, phone, CN or invoice">').appendTo(panel);
    const note = $('<div class="text-muted small mb-2"></div>').appendTo(panel);
    const filters = $('<div class="mb-2" style="display:flex;flex-wrap:wrap;gap:5px"></div>').appendTo(panel);
    const table = $('<div class="table-responsive" style="max-height:52vh;overflow:auto"></div>').appendTo(panel);
    const pager = $('<div class="mt-2"></div>').appendTo(panel);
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
                $('<button type="button" class="btn btn-xs"></button>')
                    .text((key||"All exceptions")+" ("+n+")")
                    .toggleClass(key===category?"btn-primary":"btn-default",true)
                    .on("click",()=>{category=key;offset=0;render();}).appendTo(filters);
            }
        }
        const subset = category ? records.filter(r=>(r.review_category||"Other")===category) : records;
        const filtered = subset.filter(r=>!query || [r.cn,r.buyer,r.phone,r.invoices,r.invoice,r.reason,r.issue]
            .join(" ").toLowerCase().includes(query));
        page = filtered.slice(offset,offset+size);
        nav.children().each((i,el)=>$(el).toggleClass("btn-primary", i===active).toggleClass("btn-default", i!==active));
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
                '<button type="button" class="btn btn-default btn-xs mt-1" data-variance="'+i+'">Review PKR 1</button>' :
                manager && r.can_link ?
                '<button type="button" class="btn btn-default btn-xs mt-1" data-link="'+i+'">Link invoice</button>' : "";
            const sub = value => value === "" || value == null ? "" :
                '<div class="text-muted small">'+esc(value)+'</div>';
            const saleLink = (name,j) => '<button type="button" class="btn btn-link p-0 text-left" style="font-size:inherit;overflow-wrap:anywhere" data-sale="'+i+'" data-idx="'+j+'">'+esc(name)+'</button>';
            const returnInfo = r.returned ? sub(r.received_return ? "Physical receipt recorded" :
                r.shipment ? "Receipt not recorded" : "No shipment on file") : "";
            const shipmentLink = r.shipment ? '<div><button type="button" class="btn btn-default btn-xs" data-ship="'+i+'">View shipment</button></div>' : "";
            const cells = excluded ? [saleLink(r.invoice,0),esc(r.date),esc(r.reason)] : [
                esc(r.buyer)+sub(r.phone),
                esc(r.cn)+sub(r.date),
                (r.invoices.map(saleLink).join("<br>") || "—")+sub(r.invoice_date),
                "COD "+esc(r.cod)+sub(r.total ? "Inv "+r.total : "")+sub("Fee "+r.fee),
                esc(r.status)+sub(r.reason)+returnInfo+shipmentLink,
                esc(r.issue)+sub(r.balance !== "" && r.balance != null ? "Open PKR "+r.balance : "")+
                    (action ? "<div>"+action+"</div>" : "")
            ];
            return "<tr>"+cells.map((x,j)=>'<td data-label="'+esc(labels[j])+'">'+x+"</td>").join("")+"</tr>";
        }).join("");
        table.html('<table class="table table-bordered ec-parcel-table"><thead><tr>'+
            labels.map((x,j)=>'<th scope="col" style="width:'+widths[j]+'%">'+esc(x)+"</th>").join("")+
            "</tr></thead><tbody>"+body+"</tbody></table>"+
            (page.length ? "" : '<div class="text-muted p-3">No results in this tab.</div>'));
        pager.empty();
        for (const [label,delta] of [["Previous",-size],["Next",size]]) {
            $('<button type="button" class="btn btn-xs btn-default mr-2"></button>').text(label)
                .prop("disabled",offset+delta<0||offset+delta>=filtered.length)
                .on("click",()=>{offset+=delta;render();}).appendTo(pager);
        }
        pager.append($("<span>").text((filtered.length?offset+1:0)+"–"+(offset+page.length)+" / "+filtered.length));
        table.scrollTop(0);
    }
    tabs.forEach(([label,rows],i)=>{
        $('<button type="button" class="btn btn-sm"></button>').text(label+" ("+rows.length+")")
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
                const box = dialog.fields_dict.results.$wrapper;
                const body = rows.map((r,i)=>"<tr><td>"+(r.issue?"":"<input type='checkbox' value='"+i+"'>")+
                    "</td>"+[r.cn,r.invoice,r.cod,r.fee,r.status,r.issue||__("Ready")].map(x=>"<td>"+esc(x)+"</td>").join("")+"</tr>");
                box.html("<p>"+ready.length+" / "+rows.length+" eligible</p>"+
                    "<button type='button' class='btn btn-default btn-xs'>Select first 50 eligible</button>"+
                    "<div style='max-height:50vh;overflow:auto'><table class='table'><thead><tr><th></th><th>CN</th>"+
                    "<th>Invoice</th><th>COD</th><th>Fee</th><th>Status</th><th>Review</th></tr></thead><tbody>"+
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
                            "<div style='max-height:35vh;overflow:auto'>" + listing + "</div>", async () => {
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
                const wrapper = dialog.fields_dict.results.$wrapper;
                const body = rows.map((r,i) => "<tr><td>" + (enabled && !r.issue && !r.open_balance ?
                    '<input type="checkbox" aria-label="Select row ' + (i+1) + '" value="' + i + '">' : "") +
                    "</td>" + [r.invoice, r.date, r.total, r.reference, r.cn, r.booked, r.cod, r.fee,
                    r.status, r.issue || (r.open_balance ? "Match · balance open" : "Match"), r.suggestions.join(", ")]
                    .map(v => "<td>" + escape(v) + "</td>").join("") + "</tr>");
                wrapper.html(
                    escape(dates.from_date)+" – "+escape(dates.to_date)+" · "+rows.length+" invoices<br><b>" + (rows.length-count) + " matched · " + count + " for review or already linked</b>" +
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

function openHistoricalClearance(frm) {
    const review = frm.doc.name;
    const esc = x => frappe.utils.escape_html(String(x ?? ""));
    const money = x => "PKR " + Number(x || 0).toLocaleString("en-US",
        {minimumFractionDigits: 2, maximumFractionDigits: 2});
    let lastArgs = null, lastCsv = "";
    const dialog = new frappe.ui.Dialog({
        title: __("Historical Clearance — past parcels and cutover"),
        size: "extra-large",
        fields: [
            {fieldname: "intro", fieldtype: "HTML", options:
                "<p>" + __("Paste the CNs from your payout slips. Every parcel in this file is " +
                "classified as cleared or still open, so the past can be closed and new " +
                "orders start clean from the cutover date. Nothing is posted to accounts " +
                "or stock.") + "</p>"},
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
            if (frm.doc.name !== review || frm.is_dirty()) {
                return frappe.msgprint(__("Save and reopen the review."));
            }
            lastArgs = {review, cleared_cns: values.cleared_cns || "",
                        cutover_date: values.cutover_date || ""};
            const {message: result} = await frappe.call({
                method: "ecommerce_management.clearance.run_clearance",
                args: lastArgs, freeze: true
            });
            lastCsv = result.csv || "";
            render(result);
        }
    });
    const box = dialog.fields_dict.results.$wrapper;
    function render(result) {
        const totals = result.totals || {};
        const classRows = Object.keys(result.labels || {}).map(klass =>
            "<tr><td>" + esc(result.labels[klass]) + "</td><td class='text-right'>" +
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
                "</td><td class='text-right'>" + esc(money(value)) + "</td></tr>").join("");
        const openList = (title, cns) => cns && cns.length ?
            "<p><b>" + esc(title) + " (" + cns.length + "):</b><br>" +
            cns.map(esc).join(", ") + "</p>" : "";
        box.html(
            "<div style='display:flex;gap:16px;flex-wrap:wrap'>" +
            "<div style='flex:1 1 300px'><h5>" + __("Parcels by class") + "</h5>" +
            "<table class='table table-bordered'><tbody>" + classRows + "</tbody></table></div>" +
            "<div style='flex:1 1 300px'><h5>" + __("Open balances for cutover") + "</h5>" +
            "<table class='table table-bordered'><tbody>" + totalRows + "</tbody></table></div></div>" +
            openList(__("Delivered, COD not yet cleared"), result.open_cns?.delivered_not_cleared) +
            openList(__("Returns, charges still open"), result.open_cns?.return_charges_open) +
            openList(__("Slip CNs not in this file"), result.unknown_cleared_cns) +
            "<p class='text-muted'>" + __("Summary saved on this review. Re-running updates it. " +
                "Parcels without an ERP invoice are recorded in this result and the CSV only — " +
                "no ERP document is created for them.") + "</p>" +
            "<button type='button' class='btn btn-default btn-sm ec-clearance-csv'>" +
            __("Download CSV") + "</button> " +
            "<button type='button' class='btn btn-primary btn-sm ec-clearance-archive'>" +
            __("Archive cleared parcels") + "</button>");
        box.find(".ec-clearance-csv").on("click", () => {
            const url = URL.createObjectURL(new Blob([lastCsv], {type: "text/csv"}));
            const link = document.createElement("a");
            link.href = url;
            link.download = "historical-clearance-" + review + ".csv";
            link.click();
            URL.revokeObjectURL(url);
        });
        box.find(".ec-clearance-archive").on("click", () => {
            frappe.confirm(__("Archive cleared delivered parcels as locked historical " +
                "shipments? Only parcels with a matched, fully paid invoice are archived. " +
                "Parcels without an invoice stay in the clearance result only. " +
                "No accounting, stock or settlement effect. Safe to re-run."), async () => {
                const {message: outcome} = await frappe.call({
                    method: "ecommerce_management.clearance.archive_cleared",
                    args: lastArgs, freeze: true
                });
                const lines = Object.entries(outcome.counts || {})
                    .map(([key, n]) => esc(key) + ": " + esc(n)).join("<br>");
                frappe.msgprint(__("Archive finished.") + "<br>" + lines);
                frm.reload_doc();
            });
        });
    }
    dialog.show();
}
