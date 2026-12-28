frappe.ui.form.on("EC Settlement", {
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;
        frm.add_custom_button(__("Paste or Scan CNs"), () => frappe.prompt(
            [{fieldname: "numbers", label: __("One tracking number per line"), fieldtype: "Small Text", reqd: 1}],
            ({numbers}) => {
                const existing = new Set((frm.doc.collections || []).map(row => row.shipment));
                for (const shipment of numbers.trim().split(/[\s,]+/)) {
                    if (!shipment || existing.has(shipment)) continue;
                    frm.add_child("collections", {shipment});
                    existing.add(shipment);
                }
                frm.refresh_field("collections");
                frm.dirty();
            }, __("Collect delivered COD"), __("Add to voucher")
        ));
    }
});
