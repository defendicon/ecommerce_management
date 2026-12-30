(() => {
    frappe.ui.form.on("Item", {
        refresh(frm) {
            if (frm.is_new()) return;
            frm.add_custom_button(__("Bundle Recipe"), async () => {
                // Recipes are keyed by the Shopify combo SKU; a combo needs
                // no ERP Item, but from an Item we can open the recipe whose
                // SKU equals this item code (or a legacy parent-item one).
                const bySku = await frappe.db.get_value(
                    "EC Product Bundle", {shopify_sku: frm.doc.name}, "name");
                const byParent = bySku && bySku.message && bySku.message.name
                    ? bySku
                    : await frappe.db.get_value(
                        "EC Product Bundle", {parent_item: frm.doc.name}, "name");
                const name = byParent && byParent.message && byParent.message.name;
                if (name) {
                    frappe.set_route("Form", "EC Product Bundle", name);
                } else {
                    frappe.new_doc("EC Product Bundle", {
                        shopify_sku: frm.doc.name,
                        bundle_title: frm.doc.item_name || frm.doc.name
                    });
                }
            }, __("Ecommerce"));
        }
    });
})();
