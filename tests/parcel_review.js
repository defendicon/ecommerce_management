// Smoke test the review form against a lightweight Frappe/jQuery stub.
const assert = require("node:assert/strict");
const nodes = [];
class Element {
    constructor(html) { this.tag=html; this.items=[]; this.events={}; nodes.push(this); }
    text(t) { this.label=t; return this; }
    appendTo(p) { p.items.push(this); return this; }
    append(el) { el.appendTo(this); return this; }
    empty() { this.items=[]; return this; }
    children() { return {each:fn=>this.items.forEach((el,i)=>fn(i,el))}; }
    on(k,...args) { this.events[k]=args.at(-1); return this; }
    toggleClass() { return this; }
    prop() { return this; }
    val() { return this.value || ""; }
    html(t) { this.body=t; return this; }
    scrollTop() {}
}
global.$ = x=>typeof x==="string"?new Element(x):x;
global.__ = s=>s;
let hooks;
const rows = Array.from({length:83},(_,i)=>({cn:"CN-"+i,buyer:"<buyer>",phone:"123",invoices:["I"+i],
    variance_link:i===42,matched:i<41,linked:i<30,review_category:i<45?"Amount difference":"Other",returned:i>=65,bulk_ready:i===1,can_link:i===1,balance:"500",pending:i===1,needs_review:i>=41&&i<65,missing:false}));
global.frappe = {ui:{form:{on:(_,h)=>{hooks=h;}}},model:{can_read:()=>true},user:{has_role:r=>r==="Accounts Manager"},
    utils:{escape_html:s=>s.replaceAll("<","&lt;")},call:async()=>({message:{rows,start:"2026-09-01",
        end:"2026-12-23",included:53,excluded:[{invoice:"Out",reason:"Outside dates"}]}})};
require("../ecommerce_management/ecommerce_management/doctype/ec_booking_review/ec_booking_review.js");
const frm={doc:{name:"Review"},is_new:()=>false,is_dirty:()=>false,add_custom_button(){},
           fields_dict:{parcel_review:{$wrapper:new Element("")}}};
hooks.refresh(frm);
setImmediate(()=>{
    const table=nodes.find(x=>x.body);
    const search=nodes.find(x=>x.tag.includes('type="search"'));
    const click=label=>nodes.find(x=>x.label===label).events.click();
    const count=()=>table.body.split("<tbody>")[1].split("<tr>").length-1;
    assert.ok(nodes.some(x=>x.label==="Bulk Link (1)"));
    assert.equal(count(),50);
    assert.ok(!table.body.includes("<buyer>"));
    click("Next");
    assert.equal(count(),33);
    click("Matched (41)");
    assert.equal(count(),41);
    click("Linked (30)");
    assert.equal(count(),30);
    click("Needs Review (24)");
    click("Amount difference (4)");
    assert.equal(count(),4);
    assert.ok(table.body.includes('data-variance="1"'));
    click("Matched (41)");
    search.value="CN-31";
    search.events.input();
    assert.equal(count(),1);
    search.value="";
    click("Excluded Invoices (1)");
    assert.ok(table.body.includes("Outside dates"));
    click("Payment Pending (1)");
    assert.equal(count(),1);
    assert.ok(table.body.includes('data-link="0"'));
    assert.ok(table.body.includes('Open PKR 500'));
    assert.ok(table.body.includes('data-label="Review / balance"'));
    assert.ok(!table.body.includes('1040px'));
    console.log("Parcel review tabs, search, escaping and pagination passed");
});
