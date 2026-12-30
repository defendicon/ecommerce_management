(() => {
    frappe.ui.form.on("Item", {
        refresh(frm) {
            if (frm.is_new()) return;
            frm.add_custom_button(__("Bundle Recipe"), async () => {
                // Bundle autoname is the combo item code.
                const exists = await frappe.db.exists("EC Product Bundle", frm.doc.name);
                if (exists) {
                    frappe.set_route("Form", "EC Product Bundle", frm.doc.name);
                } else {
                    frappe.new_doc("EC Product Bundle", {parent_item: frm.doc.name});
                }
            }, __("Ecommerce"));
        }
    });
})();
