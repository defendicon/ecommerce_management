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
        let rows = [], erpOnly = [], erpItems = [];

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
            erpItems = message.erp_items || [];
            const pickerOptions = erpItems.map(item =>
                "<option value='" + esc(item.item_code) + "'>" +
                esc(item.item_code) + " — " + esc(item.item_name) + "</option>").join("");
            const body = rows.map((row, i) => {
                const [color, label] = BADGES[row.status] || ["grey", row.status];
                const selectable = ["missing_in_erp", "empty_sku", "mapped",
                    "bundle_mapped", "conflict"].includes(row.status);
                const check = selectable
                    ? "<input type='checkbox' class='ec-shopify-variant' value='" + i + "'>"
                    : "";
                const sku = row.status === "empty_sku" ||
                        (row.status === "bundle_mapped" && !row.sku)
                    ? "<input type='text' class='form-control input-xs ec-sku-input' data-row='" + i +
                      "' value='" + esc(row.suggested_sku) + "' style='min-width:150px'>"
                    : row.status === "missing_in_erp"
                    ? "<input type='text' class='form-control input-xs ec-sku-input' data-row='" + i +
                      "' value='" + esc(row.sku) + "' style='min-width:150px' title='" +
                      esc(__("SKU written to Shopify only if Link is run with SKU writing ticked")) + "'>"
                    : esc(row.sku);
                // Existing-item picker for manual linking: the product may
                // already exist in ERP under a different code.
                const picker = ["missing_in_erp", "empty_sku"].includes(row.status)
                    ? "<input type='text' class='form-control input-xs ec-link-item' data-row='" + i +
                      "' list='ec-erp-items' placeholder='" +
                      esc(__("Existing ERP item code")) + "' style='min-width:170px'>"
                    : "";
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
                        : picker ||
                          esc(row.item_code || "—") +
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
                    "If a product already exists in both ERP and Shopify under a " +
                    "different code, pick the existing ERP item in its row and Link " +
                    "it — nothing is created, and order import then uses that item " +
                    "even if the Shopify SKU differs or is empty. " +
                    "Combos with free gifts use a bundle recipe keyed by the Shopify " +
                    "SKU — no ERP combo item is created for them. " +
                    "Writing to Shopify needs the write_products scope.") + "</p>" +
                "<datalist id='ec-erp-items'>" + pickerOptions + "</datalist>" +
                (message.erp_items_capped
                    ? "<p class='text-muted'>" + __("ERP item picker shows the first {0} of {1} active stock items; type the exact Item code if yours is not listed.",
                        [erpItems.length, message.total_erp_items]) + "</p>" : "") +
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
                "<button type='button' class='btn btn-default btn-xs ec-link'>" +
                __("Link selected to ERP item") + "</button>" +
                "<label style='font-weight:normal;margin:0'>" +
                "<input type='checkbox' class='ec-link-write-sku'> " +
                __("Also write SKU to Shopify") + "</label>" +
                "<button type='button' class='btn btn-default btn-xs ec-unlink'>" +
                __("Unlink selected") + "</button>" +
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
            box.find(".ec-link").on("click", () => {
                const selected = selectedRows().filter(row =>
                    ["missing_in_erp", "empty_sku"].includes(row.status));
                const writeSku = box.find(".ec-link-write-sku").is(":checked");
                const entries = selected.map(row => {
                    const i = rows.indexOf(row);
                    return {
                        variant_id: row.variant_id,
                        item_code: (box.find(".ec-link-item[data-row='" + i + "']").val() || "").trim(),
                        sku: (box.find(".ec-sku-input[data-row='" + i + "']").val() || "").trim(),
                        write_sku: writeSku
                    };
                });
                if (entries.some(entry => !entry.item_code)) {
                    return frappe.msgprint(
                        __("Pick an existing ERP item in every selected row first."));
                }
                confirmRun(__("Link {0} Shopify variants to existing ERP items?", [selected.length]),
                    selected.length,
                    __("Nothing is created or deleted and prices are untouched; the " +
                       "Shopify variant ID is stored on the ERP item you picked, so " +
                       "order import uses that item even if its code differs from " +
                       "the Shopify SKU or the SKU is empty.") +
                    (writeSku
                        ? "<br>" + __("The SKU in each row will also be written to " +
                            "Shopify (write_products scope required). If that write " +
                            "fails, the ERP link is still saved and the failure is " +
                            "reported per row.")
                        : "<br>" + __("The Shopify SKU is left as it is.")),
                    () => run("ecommerce_management.products.link_items_to_shopify", {
                        selection: JSON.stringify(entries)
                    }, __("Link to ERP item")));
            });
            box.find(".ec-unlink").on("click", () => {
                const selected = selectedRows().filter(row =>
                    ["mapped", "conflict"].includes(row.status));
                confirmRun(__("Unlink {0} Shopify variants from ERP items?", [selected.length]),
                    selected.length,
                    __("Only the stored Shopify link fields on the ERP item are " +
                       "cleared. Nothing is deleted, prices are untouched and the " +
                       "Shopify SKU is not changed, so a row mapping by SKU = Item " +
                       "code keeps mapping by SKU."),
                    () => run("ecommerce_management.products.unlink_items_from_shopify", {
                        selection: JSON.stringify(selected.map(row => ({
                            variant_id: row.variant_id, item_code: row.item_code
                        })))
                    }, __("Unlink")));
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
