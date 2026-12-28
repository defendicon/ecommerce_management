// Run with node tests/booking_form.js. No Frappe site or network required.
const assert = require("node:assert/strict");
global.__ = text => text;
let hooks, dialog, confirm, recorded;
const buttons = new Map();
const indicators = [];
global.frappe = {
    model: {can_read: () => true},
    ui: {
        form: {on: (type, obj) => {hooks = obj;}},
        Dialog: class {
            constructor(opts) { dialog = opts; }
            show() {}
            hide() {}
            get_primary_btn() { return {prop() {}}; }
        }
    },
    datetime: {get_today: () => "2026-12-28"},
    utils: {escape_html: String},
    confirm: (text, fn) => { confirm = fn; },
    show_alert() {},
    async call({method, args}) {
        if (method.endsWith(".online_customer")) return {message: "Shop"};
        if (method.endsWith(".overview")) {
            return {message: recorded ? {name: "00123", delivery: "Booked", payment: "Unpaid"} : {can_book:true, default_courier:"PostEx"}};
        }
        assert.equal(method, "ecommerce_management.booking.book");
        recorded = args;
        return {message: args.tracking};
    }
};
require("../ecommerce_management/public/js/invoice.js");
const frm = {
    doc: {name:"INV", company:"Co", customer:"Shop", docstatus:1, outstanding_amount:1200},
    fields_dict: Object.fromEntries(["cn","terms","order","buyer","phone","fee"].map(k=>["custom_ec_"+k,{df:{}}])),
    dashboard: {add_indicator: label=>indicators.push(label)},
    is_dirty: () => false,
    toggle_display() {},
    add_custom_button: (name, fn) => buttons.set(name, fn),
    remove_custom_button: name => buttons.delete(name),
    reload_doc() { buttons.clear(); return hooks.refresh(frm); }
};
(async () => {
    await hooks.refresh(frm);
    buttons.get("E-Commerce Details")();
    assert.deepEqual(dialog.fields.map(f => f.fieldname), ["custom_ec_order","custom_ec_buyer","custom_ec_phone"]);
    buttons.get("Book Shipment")();
    const defaults = Object.fromEntries(dialog.fields.map(f=>[f.fieldname, f.default]));
    assert.equal(defaults.terms,"Credit");
    assert.equal(defaults.cod,1200);
    assert.equal(defaults.courier,"PostEx");
    dialog.primary_action({...defaults, courier:"TCS", fee:210, tracking:"00123"});
    dialog.primary_action({...defaults, courier:"TCS", fee:210, tracking:"00123",
        terms:"Already Accounted", booking_journal:"JV1"});
    assert.equal(recorded, undefined);
    await confirm();
    assert.equal(recorded.courier,"TCS");
    assert.equal(recorded.invoice,"INV");
    assert.equal(recorded.fee,210);
    assert.equal(recorded.booking_journal,"JV1");
    assert.ok(buttons.has("View Shipment"));
    assert.ok(!buttons.has("Book Shipment"));
    assert.ok(indicators.includes("Delivery · Booked"));
    assert.ok(indicators.includes("COD · Unpaid"));
    console.log("Booking confirmation, buttons and indicators passed");
})().catch(error => {console.error(error);process.exitCode=1;});
