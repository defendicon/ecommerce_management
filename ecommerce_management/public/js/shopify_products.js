(() => {
    const esc = value => frappe.utils.escape_html(String(value ?? ""));
    const BADGES = {
        mapped: ["green", __("Mapped")],
        bundle_mapped: ["blue", __("Bundle mapped — no ERP item needed")],
        missing_in_erp: ["orange", __("Missing in ERP")],
        empty_sku: ["red", __("Empty SKU")],
        duplicate_sku: ["red", __("Duplicate SKU")],
        conflict: ["red", __("Conflict")]
    };

    async function openShopifyProducts() {
        const dialog = new frappe.ui.Dialog({
            title: __("Shopify Products — sync by SKU"),
            size: "extra-large",
            fields: [{fieldtype: "HTML", fieldname: "products"}]
        });
        const box = dialog.fields_dict.products.$wrapper;
        let rows = [], erpOnly = [];

        const selectedRows = () => Array.from(
            box.find("input.ec-shopify-variant:checked"), el => rows[Number(el.value)]);
        const selectedErp = () => Array.from(
            box.find("input.ec-erp-item:checked"), el => erpOnly[Number(el.value)]);

        async function run(method, args, label) {
            const {message: results} = await frappe.call({method, args, freeze: true});
            const lines = (results || []).map(row =>
                esc(row.item_code || row.sku || row.variant_id) + ": " +
                esc(row.status) + (row.error ? " — " + esc(row.error) : ""));
            frappe.msgprint({title: label, message: lines.join("<br>")});
            await load();
            if (cur_list && cur_list.doctype === "Item") cur_list.refresh();
        }

        function confirmRun(title, count, note, action) {
            if (!count) return frappe.msgprint(__("Select at least one row."));
            frappe.confirm(title + "<br>" + note, action);
        }

        async function load() {
            box.html("<p class='text-muted'>" + __("Loading Shopify products…") + "</p>");
            const {message} = await frappe.call({
                method: "ecommerce_management.products.list_product_sync", freeze: true
            });
            rows = message.rows || [];
            erpOnly = message.erp_only || [];
            const body = rows.map((row, i) => {
                const [color, label] = BADGES[row.status] || ["grey", row.status];
                const selectable = ["missing_in_erp", "empty_sku", "mapped", "bundle_mapped"].includes(row.status);
                const check = selectable
                    ? "<input type='checkbox' class='ec-shopify-variant' value='" + i + "'>"
                    : "";
                const sku = row.status === "empty_sku" ||
                        (row.status === "bundle_mapped" && !row.sku)
                    ? "<input type='text' class='form-control input-xs ec-sku-input' data-row='" + i +
                      "' value='" + esc(row.suggested_sku) + "' style='min-width:150px'>"
                    : esc(row.sku);
                const diff = row.diff && row.diff.length
                    ? "<div class='text-muted'>" + __("Differs: {0}", [row.diff.join(", ")]) + "</div>"
                    : "";
                const note = row.note ? "<div class='text-muted'>" + esc(row.note) + "</div>" : "";
                return "<tr><td>" + check + "</td><td>" + esc(row.title) +
                    (row.variant && row.variant.toLowerCase() !== "default title"
                        ? "<div class='text-muted'>" + esc(row.variant) + "</div>" : "") +
                    "</td><td>" + sku + "</td><td>" + esc(row.price) + "</td><td>" +
                    (row.status === "bundle_mapped"
                        ? esc(row.bundle_summary || __("Bundle recipe"))
                        : esc(row.item_code || "—") +
                          (row.item_name ? "<div class='text-muted'>" + esc(row.item_name) + "</div>" : "")) +
                    "</td><td><span class='indicator-pill " + color + "'>" + label + "</span>" +
                    diff + note + "</td></tr>";
            }).join("");
            const erpBody = erpOnly.map((item, i) =>
                "<tr><td><input type='checkbox' class='ec-erp-item' value='" + i + "'></td><td>" +
                esc(item.item_code) + "</td><td>" + esc(item.item_name) + "</td></tr>").join("");
            box.html(
                "<p>" + __("SKU is the shared identity: Shopify variant SKU = ERP Item code. " +
                    "Only SKU and name sync — prices never sync in either direction, because " +
                    "online and retail prices differ. The Shopify price shown is information " +
                    "only; it appears on imported order lines, never in the Item master. " +
                    "Preview first; only selected rows change, and nothing is deleted. " +
                    "Combos with free gifts use a bundle recipe keyed by the Shopify " +
                    "SKU — no ERP combo item is created for them. " +
                    "Writing to Shopify needs the write_products scope.") + "</p>" +
                "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px'>" +
                "<button type='button' class='btn btn-default btn-xs ec-refresh'>" + __("Refresh") + "</button>" +
                "<button type='button' class='btn btn-primary btn-xs ec-create'>" +
                __("Create selected in ERP") + "</button>" +
                "<button type='button' class='btn btn-default btn-xs ec-update-erp'>" +
                __("Update ERP name from Shopify") + "</button>" +
                "<button type='button' class='btn btn-default btn-xs ec-push-mapped'>" +
                __("Push ERP name/SKU to Shopify") + "</button>" +
                "<button type='button' class='btn btn-default btn-xs ec-bundle'>" +
                __("Bundle recipe for selected") + "</button>" +
                "<span class='ec-count text-muted'></span></div>" +
                (rows.length
                    ? "<div class='table-responsive' style='max-height:42vh;overflow:auto'>" +
                      "<table class='table table-bordered'><thead><tr><th></th><th>" + __("Shopify product") +
                      "</th><th>SKU</th><th>" + __("Shopify price PKR (info only)") + "</th><th>" + __("ERP Item") +
                      "</th><th>" + __("Status") + "</th></tr></thead><tbody>" + body +
                      "</tbody></table></div>" +
                      (message.total_rows > rows.length
                          ? "<p class='text-muted'>" + __("Showing {0} of {1} variants.",
                              [rows.length, message.total_rows]) + "</p>" : "")
                    : "<p>" + __("No Shopify products found.") + "</p>") +
                "<h5 style='margin-top:14px'>" + __("ERP items not on Shopify") + "</h5>" +
                (erpOnly.length
                    ? "<div class='table-responsive' style='max-height:24vh;overflow:auto'>" +
                      "<table class='table table-bordered'><thead><tr><th></th><th>" + __("Item code (SKU)") +
                      "</th><th>" + __("Item name") +
                      "</th></tr></thead><tbody>" + erpBody + "</tbody></table></div>" +
                      "<button type='button' class='btn btn-primary btn-xs ec-push-erp'>" +
                      __("Push selected to Shopify (draft)") + "</button>"
                    : "<p class='text-muted'>" + __("Every stock item is mapped.") + "</p>"));

            const count = () => box.find(".ec-count").text(
                box.find("input.ec-shopify-variant:checked").length + " " + __("Shopify rows selected") +
                " · " + box.find("input.ec-erp-item:checked").length + " " + __("ERP items selected"));
            box.off("change.ec-products").on(
                "change.ec-products", "input.ec-shopify-variant, input.ec-erp-item", count);
            count();
            box.find(".ec-refresh").on("click", load);
            box.find(".ec-create").on("click", () => {
                // Bundle-mapped rows with an empty SKU are included so the
                // confirmed SKU is written back to Shopify and the recipe;
                // they still never create a combo item.
                const selected = selectedRows().filter(row =>
                    ["missing_in_erp", "empty_sku"].includes(row.status) ||
                    (row.status === "bundle_mapped" && !row.sku));
                confirmRun(__("Create {0} ERP Items from Shopify?", [selected.length]),
                    selected.length,
                    __("Empty-SKU rows use the SKU in the box and write it back to Shopify " +
                       "(write_products scope required). Existing items are linked, never " +
                       "overwritten, and bundle-mapped combos never create an item. " +
                       "Shopify prices are not saved to the Item master."),
                    () => run("ecommerce_management.products.create_items_from_shopify", {
                        selection: JSON.stringify(selected.map(row => ({
                            variant_id: row.variant_id,
                            sku: !row.sku
                                ? box.find(".ec-sku-input[data-row='" + rows.indexOf(row) + "']").val()
                                : row.sku
                        })))
                    }, __("Create in ERP")));
            });
            box.find(".ec-update-erp").on("click", () => {
                const selected = selectedRows().filter(row => row.status === "mapped");
                confirmRun(__("Update {0} ERP items from Shopify?", [selected.length]),
                    selected.length,
                    __("Item name will be overwritten from Shopify. Prices are not synced; " +
                       "the ERP retail price stays untouched."),
                    () => run("ecommerce_management.products.update_items_from_shopify", {
                        variant_ids: JSON.stringify(selected.map(row => row.variant_id))
                    }, __("Update ERP from Shopify")));
            });
            box.find(".ec-push-mapped").on("click", () => {
                const selected = selectedRows().filter(row => row.status === "mapped");
                confirmRun(__("Push {0} ERP items to Shopify?", [selected.length]),
                    selected.length,
                    __("Shopify variant SKU (and single-variant product title) will be " +
                       "updated from ERP. Shopify prices are never overwritten. " +
                       "write_products scope required."),
                    () => run("ecommerce_management.products.push_items_to_shopify", {
                        item_codes: JSON.stringify(selected.map(row => row.item_code))
                    }, __("Push to Shopify")));
            });
            box.find(".ec-bundle").on("click", () => {
                const selected = selectedRows();
                if (selected.length !== 1) {
                    return frappe.msgprint(
                        __("Select exactly one Shopify row for its bundle recipe."));
                }
                const row = selected[0];
                dialog.hide();
                if (row.status === "bundle_mapped" && row.bundle_name) {
                    frappe.set_route("Form", "EC Product Bundle", row.bundle_name);
                    return;
                }
                const sku = row.sku || (row.status === "empty_sku"
                    ? box.find(".ec-sku-input[data-row='" + rows.indexOf(row) + "']").val()
                    : "");
                frappe.new_doc("EC Product Bundle", {
                    shopify_sku: sku || "",
                    shopify_variant_id: row.variant_id,
                    bundle_title: row.title + (row.variant &&
                        row.variant.toLowerCase() !== "default title"
                        ? " (" + row.variant + ")" : "")
                });
            });
            box.find(".ec-push-erp").on("click", () => {
                const selected = selectedErp();
                confirmRun(__("Push {0} ERP items to Shopify?", [selected.length]),
                    selected.length,
                    __("New products are created as drafts with price 0.00; set the online " +
                       "price in Shopify admin before activating them. The ERP retail " +
                       "price is not pushed. write_products scope required."),
                    () => run("ecommerce_management.products.push_items_to_shopify", {
                        item_codes: JSON.stringify(selected.map(item => item.item_code))
                    }, __("Push to Shopify")));
            });
        }

        dialog.show();
        await load();
    }

    window.ec_open_shopify_products = openShopifyProducts;

    const previous = frappe.listview_settings["Item"] || {};
    const previous_onload = previous.onload;
    frappe.listview_settings["Item"] = {
        ...previous,
        onload(listview) {
            if (previous_onload) previous_onload(listview);
            if (frappe.model.can_read("Item")) {
                listview.page.add_inner_button(__("Shopify Products"), openShopifyProducts);
            }
        }
    };
})();
