(() => {
    const esc = value => frappe.utils.escape_html(String(value ?? ""));
    const BADGES = {
        mapped: ["green", __("Mapped")],
        bundle_mapped: ["blue", __("Bundle mapped")],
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
        let rows = [], erpOnly = [], filter = "all";

        const selectedRows = () => Array.from(
            box.find("input.ec-shopify-variant:checked"), el => rows[Number(el.value)]);
        const selectedErp = () => Array.from(
            box.find("input.ec-erp-item:checked"), el => erpOnly[Number(el.value)]);

        // Existing-item search dropdown for manual linking. The panel is
        // appended to <body> and positioned fixed, because the table
        // container scrolls (overflow:auto) and would clip a panel
        // rendered inside a cell.
        const panel = document.createElement("div");
        panel.className = "ec-item-search-panel";
        panel.style.cssText = "position:fixed;z-index:2000;display:none;" +
            "background:var(--fg-color,#fff);color:var(--text-color,#333);" +
            "border:1px solid var(--border-color,#d1d8dd);border-radius:6px;" +
            "box-shadow:0 6px 18px rgba(0,0,0,.18);max-height:260px;overflow:auto";
        document.body.appendChild(panel);
        let activeInput = null, searchItems = [], highlighted = -1;
        let searchTimer = null, searchSeq = 0, suppressFocusSearch = false;

        function closeSearch() {
            panel.style.display = "none";
            activeInput = null;
            searchItems = [];
            highlighted = -1;
            if (searchTimer) clearTimeout(searchTimer);
        }

        function positionPanel() {
            if (!activeInput) return;
            const rect = activeInput.getBoundingClientRect();
            panel.style.left = rect.left + "px";
            panel.style.width = Math.max(rect.width, 300) + "px";
            panel.style.display = "block";
            const height = panel.offsetHeight;
            panel.style.top = (rect.bottom + 2 + height <= window.innerHeight ||
                rect.top < height)
                ? (rect.bottom + 2) + "px"
                : (rect.top - height - 2) + "px";
        }

        function renderSearch(state) {
            if (!activeInput) return;
            if (state === "loading") {
                panel.innerHTML = "<div class='text-muted' style='padding:8px 10px'>" +
                    esc(__("Searching items…")) + "</div>";
            } else if (!searchItems.length) {
                panel.innerHTML = "<div class='text-muted' style='padding:8px 10px'>" +
                    esc(__("No items found. Check the spelling, or that the item is not disabled.")) +
                    "</div>";
            } else {
                panel.innerHTML = searchItems.map((item, i) =>
                    "<div class='ec-item-search-row' data-index='" + i + "' style='padding:7px 10px;" +
                    "cursor:pointer;" + (i === highlighted
                        ? "background:var(--control-bg,#f4f5f6);" : "") + "'>" +
                    "<div>" + esc(item.item_code) +
                    (item.is_stock_item ? ""
                        : " <span class='indicator-pill grey'>" + esc(__("non-stock")) + "</span>") +
                    "</div>" +
                    (item.item_name && item.item_name !== item.item_code
                        ? "<div class='text-muted'>" + esc(item.item_name) + "</div>" : "") +
                    "</div>").join("");
            }
            positionPanel();
        }

        async function runSearch(input) {
            const seq = ++searchSeq;
            renderSearch("loading");
            try {
                const {message} = await frappe.call({
                    method: "ecommerce_management.products.search_erp_items",
                    args: {txt: input.value || ""}
                });
                if (seq !== searchSeq || activeInput !== input) return;
                searchItems = message || [];
                highlighted = searchItems.length ? 0 : -1;
                renderSearch();
            } catch (error) {
                if (seq !== searchSeq || activeInput !== input) return;
                searchItems = [];
                highlighted = -1;
                renderSearch();
            }
        }

        function scheduleSearch(input) {
            activeInput = input;
            if (searchTimer) clearTimeout(searchTimer);
            searchTimer = setTimeout(() => runSearch(input), 250);
        }

        function pickItem(index) {
            const item = searchItems[index];
            if (!item || !activeInput) return;
            const input = activeInput;
            input.value = item.item_code;
            // Picking an item implies linking this row: tick it.
            const check = input.closest("tr") &&
                input.closest("tr").querySelector("input.ec-shopify-variant");
            if (check && !check.checked) {
                check.checked = true;
                check.dispatchEvent(new Event("change", {bubbles: true}));
            }
            closeSearch();
            suppressFocusSearch = true;
            input.focus();
            suppressFocusSearch = false;
        }

        panel.addEventListener("mousedown", event => {
            const row = event.target.closest(".ec-item-search-row");
            if (row) {
                event.preventDefault();
                pickItem(Number(row.dataset.index));
            }
        });
        const outsideClick = event => {
            if (activeInput && !panel.contains(event.target) &&
                event.target !== activeInput) closeSearch();
        };
        const closeOnScroll = event => {
            if (activeInput && event.target !== panel) closeSearch();
        };
        document.addEventListener("mousedown", outsideClick);
        document.addEventListener("scroll", closeOnScroll, true);
        window.addEventListener("resize", closeSearch);
        dialog.$wrapper.on("hidden.bs.modal", () => {
            closeSearch();
            document.removeEventListener("mousedown", outsideClick);
            document.removeEventListener("scroll", closeOnScroll, true);
            window.removeEventListener("resize", closeSearch);
            panel.remove();
        });

        box.on("focusin.ec-item-search", "input.ec-link-item", function () {
            if (suppressFocusSearch) return;
            activeInput = this;
            runSearch(this);
        });
        box.on("input.ec-item-search", "input.ec-link-item", function () {
            scheduleSearch(this);
        });
        box.on("keydown.ec-item-search", "input.ec-link-item", function (event) {
            if (event.key === "Escape") {
                closeSearch();
            } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                if (!searchItems.length) return;
                event.preventDefault();
                const step = event.key === "ArrowDown" ? 1 : -1;
                highlighted = (highlighted + step + searchItems.length) % searchItems.length;
                renderSearch();
            } else if (event.key === "Enter") {
                if (activeInput === this && searchItems.length) {
                    event.preventDefault();
                    pickItem(highlighted >= 0 ? highlighted : 0);
                }
            }
        });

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

        const FILTERS = [
            ["all", __("All")],
            ["need", __("Need action")],
            ["mapped", __("Mapped")],
            ["bundles", __("Bundles")],
            ["erp", __("ERP only")]
        ];
        const inFilter = row =>
            filter === "all" ? true :
            filter === "need" ? ["missing_in_erp", "empty_sku",
                "duplicate_sku", "conflict"].includes(row.status) :
            filter === "mapped" ? row.status === "mapped" :
            filter === "bundles" ? row.status === "bundle_mapped" : false;

        const CSS = "<style>" +
            ".ec-sp{font-size:13px}" +
            ".ec-sp-intro{display:flex;gap:12px;align-items:flex-start;justify-content:space-between;" +
            "background:var(--control-bg,#f4f5f6);border:1px solid var(--border-color,#e2e6ea);" +
            "border-radius:8px;padding:10px 12px;margin-bottom:10px}" +
            ".ec-sp-intro p{margin:0}" +
            ".ec-sp-intro details{white-space:nowrap}.ec-sp-intro details p{white-space:normal;" +
            "max-width:560px;margin-top:6px;color:var(--text-muted,#6c757d)}" +
            ".ec-sp-intro summary{cursor:pointer;color:var(--primary,#2490ef);font-weight:600}" +
            ".ec-sp-tabs{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px}" +
            ".ec-sp-tab{border:1px solid var(--border-color,#d1d8dd);background:var(--fg-color,#fff);" +
            "border-radius:999px;padding:4px 12px;cursor:pointer;font-size:12px}" +
            ".ec-sp-tab.active{background:var(--primary,#2490ef);border-color:var(--primary,#2490ef);" +
            "color:#fff;font-weight:600}" +
            ".ec-sp-tab .ec-sp-n{opacity:.75;margin-left:4px}" +
            ".ec-sp-tools{display:flex;gap:14px;flex-wrap:wrap;align-items:center;" +
            "border-top:1px solid var(--border-color,#e2e6ea);" +
            "border-bottom:1px solid var(--border-color,#e2e6ea);padding:8px 0;margin-bottom:8px}" +
            ".ec-sp-group{display:flex;gap:6px;align-items:center;flex-wrap:wrap}" +
            ".ec-sp-group+.ec-sp-group{border-left:1px solid var(--border-color,#e2e6ea);padding-left:14px}" +
            ".ec-sp-count{margin-left:auto;white-space:nowrap;color:var(--text-muted,#6c757d);font-size:12px}" +
            ".ec-sp-wrap{max-height:46vh;overflow:auto;border:1px solid var(--border-color,#e2e6ea);" +
            "border-radius:8px}" +
            ".ec-sp table{margin:0;width:100%;min-width:980px;border-collapse:separate;border-spacing:0}" +
            ".ec-sp th{position:sticky;top:0;z-index:2;background:var(--control-bg,#f4f5f6);" +
            "text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.04em;" +
            "color:var(--text-muted,#6c757d);padding:8px 10px;" +
            "border-bottom:1px solid var(--border-color,#d1d8dd)}" +
            ".ec-sp td{padding:8px 10px;vertical-align:top;" +
            "border-bottom:1px solid var(--border-color,#edf0f2)}" +
            ".ec-sp tbody tr:nth-child(even){background:rgba(127,127,127,.045)}" +
            ".ec-sp tbody tr:hover{background:rgba(36,144,239,.06)}" +
            ".ec-sp-title{font-weight:600}" +
            ".ec-sp-muted{color:var(--text-muted,#6c757d);font-size:12px;margin-top:2px}" +
            ".ec-sp-price{text-align:right;white-space:nowrap}" +
            ".ec-sp-search{position:relative;min-width:260px}" +
            ".ec-sp-search svg{position:absolute;left:8px;top:50%;transform:translateY(-50%);" +
            "width:14px;height:14px;color:var(--text-muted,#8a94a6);pointer-events:none}" +
            ".ec-sp-search input{width:100%;padding-left:28px;border:1.5px solid var(--primary,#2490ef);" +
            "border-radius:6px;background:var(--fg-color,#fff)}" +
            ".ec-sp-sku{width:180px}" +
            ".ec-sp-note{color:var(--text-muted,#6c757d);font-size:12px;margin-top:4px;max-width:240px}" +
            ".ec-sp-empty{padding:28px;text-align:center;color:var(--text-muted,#6c757d)}" +
            "@media (max-width:900px){.ec-sp-intro{flex-direction:column}" +
            ".ec-sp-group+.ec-sp-group{border-left:none;padding-left:0}}" +
            "</style>";
        const SEARCH_ICON = "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' " +
            "stroke-width='2.4' stroke-linecap='round'><circle cx='11' cy='11' r='7'/>" +
            "<line x1='16.5' y1='16.5' x2='21' y2='21'/></svg>";

        function applyFilter() {
            box.find("tr.ec-sp-row").each(function () {
                $(this).toggle(inFilter(rows[Number(this.dataset.row)]));
            });
            const visible = rows.filter(inFilter).length;
            box.find(".ec-sp-shopify").toggle(filter !== "erp");
            box.find(".ec-sp-erp").toggle(filter === "erp");
            box.find(".ec-sp-empty-shopify").toggle(filter !== "erp" && !visible);
            box.find(".ec-sp-tab").each(function () {
                $(this).toggleClass("active", this.dataset.filter === filter);
            });
        }

        async function load() {
            closeSearch();
            box.html("<p class='text-muted'>" + __("Loading Shopify products…") + "</p>");
            const {message} = await frappe.call({
                method: "ecommerce_management.products.list_product_sync", freeze: true
            });
            rows = message.rows || [];
            erpOnly = message.erp_only || [];
            const counts = {
                all: rows.length,
                need: rows.filter(row => ["missing_in_erp", "empty_sku",
                    "duplicate_sku", "conflict"].includes(row.status)).length,
                mapped: rows.filter(row => row.status === "mapped").length,
                bundles: rows.filter(row => row.status === "bundle_mapped").length,
                erp: erpOnly.length
            };
            const body = rows.map((row, i) => {
                const [color, label] = BADGES[row.status] || ["grey", row.status];
                const selectable = ["missing_in_erp", "empty_sku", "mapped",
                    "bundle_mapped", "conflict"].includes(row.status);
                const check = selectable
                    ? "<input type='checkbox' class='ec-shopify-variant' value='" + i + "'>"
                    : "";
                const sku = row.status === "empty_sku" ||
                        (row.status === "bundle_mapped" && !row.sku)
                    ? "<input type='text' class='form-control input-sm ec-sku-input ec-sp-sku' data-row='" + i +
                      "' value='" + esc(row.suggested_sku) + "'>"
                    : row.status === "missing_in_erp"
                    ? "<input type='text' class='form-control input-sm ec-sku-input ec-sp-sku' data-row='" + i +
                      "' value='" + esc(row.sku) + "' title='" +
                      esc(__("SKU written to Shopify only if Link is run with SKU writing ticked")) + "'>"
                    : "<span>" + esc(row.sku) + "</span>";
                // Existing-item search for manual linking: the product may
                // already exist in ERP under a different code. Typing
                // searches ERP items by code or name; clicking a result
                // fills in its Item code. This field must stay obvious —
                // users missed it when it blended into the table.
                const picker = ["missing_in_erp", "empty_sku"].includes(row.status)
                    ? "<div class='ec-sp-search'>" + SEARCH_ICON +
                      "<input type='text' class='form-control input-sm ec-link-item' data-row='" + i +
                      "' autocomplete='off' placeholder='" +
                      esc(__("Search existing ERP item by name or code…")) + "'></div>"
                    : "";
                const erpCell = row.status === "bundle_mapped"
                    ? "<div>" + esc(row.bundle_summary || __("Bundle recipe")) + "</div>" +
                      "<div class='ec-sp-muted'>" + __("Recipe expands on import: main full price, gifts 0.") + "</div>"
                    : picker ||
                      "<div class='ec-sp-title'>" + esc(row.item_code || "—") + "</div>" +
                      (row.item_name && row.item_name !== row.item_code
                          ? "<div class='ec-sp-muted'>" + esc(row.item_name) + "</div>" : "");
                const diff = row.diff && row.diff.length
                    ? "<div class='ec-sp-note'>" + __("Differs: {0}", [row.diff.join(", ")]) + "</div>"
                    : "";
                const note = row.note
                    ? "<div class='ec-sp-note' title='" + esc(row.note) + "'>" + esc(row.note) + "</div>"
                    : "";
                return "<tr class='ec-sp-row' data-row='" + i + "'><td>" + check + "</td>" +
                    "<td><div class='ec-sp-title'>" + esc(row.title) + "</div>" +
                    (row.variant && row.variant.toLowerCase() !== "default title"
                        ? "<div class='ec-sp-muted'>" + esc(row.variant) + "</div>" : "") +
                    "</td><td>" + sku + "</td>" +
                    "<td class='ec-sp-price'>" + esc(row.price) + "</td>" +
                    "<td>" + erpCell + "</td>" +
                    "<td><span class='indicator-pill " + color + "'>" + label + "</span>" +
                    diff + note + "</td></tr>";
            }).join("");
            const erpBody = erpOnly.map((item, i) =>
                "<tr><td><input type='checkbox' class='ec-erp-item' value='" + i + "'></td>" +
                "<td><div class='ec-sp-title'>" + esc(item.item_code) + "</div></td>" +
                "<td>" + esc(item.item_name) + "</td></tr>").join("");
            box.html(CSS + "<div class='ec-sp'>" +
                "<div class='ec-sp-intro'><p>" +
                __("Link existing ERP items or create new ones by SKU. " +
                   "Prices never sync — online and retail prices differ. " +
                   "Combos with free gifts use a bundle recipe, no combo item.") +
                "</p><details><summary>" + __("How it works") + "</summary><p>" +
                __("SKU is the shared identity: Shopify variant SKU = ERP Item code. " +
                   "Only SKU and name sync; the Shopify price is information only and " +
                   "appears on imported order lines, never in the Item master. " +
                   "Preview first: only selected rows change and nothing is deleted. " +
                   "If a product exists in both ERP and Shopify under a different code, " +
                   "search for the existing ERP item in its row and Link it. " +
                   "Writing to Shopify needs the write_products scope.") +
                "</p></details></div>" +
                "<div class='ec-sp-tabs'>" + FILTERS.map(([key, label]) =>
                    "<button type='button' class='ec-sp-tab' data-filter='" + key + "'>" +
                    esc(label) + "<span class='ec-sp-n'>" + counts[key] + "</span></button>"
                ).join("") +
                "<button type='button' class='btn btn-default btn-xs ec-refresh' " +
                "style='margin-left:auto'>" + __("Refresh") + "</button></div>" +
                "<div class='ec-sp-tools'>" +
                "<div class='ec-sp-group'>" +
                "<button type='button' class='btn btn-primary btn-sm ec-create'>" +
                __("Create in ERP") + "</button>" +
                "<button type='button' class='btn btn-primary btn-sm ec-link'>" +
                __("Link to ERP item") + "</button>" +
                "<label style='font-weight:normal;margin:0;font-size:12px'>" +
                "<input type='checkbox' class='ec-link-write-sku'> " +
                __("Also write SKU to Shopify") + "</label></div>" +
                "<div class='ec-sp-group'>" +
                "<button type='button' class='btn btn-default btn-sm ec-update-erp'>" +
                __("Update ERP name") + "</button>" +
                "<button type='button' class='btn btn-default btn-sm ec-push-mapped'>" +
                __("Push name/SKU to Shopify") + "</button>" +
                "<button type='button' class='btn btn-default btn-sm ec-bundle'>" +
                __("Bundle recipe") + "</button>" +
                "<button type='button' class='btn btn-default btn-sm ec-unlink'>" +
                __("Unlink") + "</button></div>" +
                "<span class='ec-count ec-sp-count'></span></div>" +
                "<div class='ec-sp-shopify'>" +
                (rows.length
                    ? "<div class='ec-sp-wrap'><table><thead><tr><th style='width:34px'></th><th>" +
                      __("Shopify product") + "</th><th>SKU</th>" +
                      "<th class='ec-sp-price'>" + __("Price PKR (info)") + "</th>" +
                      "<th style='min-width:280px'>" + __("ERP Item / link existing") + "</th>" +
                      "<th style='min-width:170px'>" + __("Status") +
                      "</th></tr></thead><tbody>" + body + "</tbody></table>" +
                      "<div class='ec-sp-empty ec-sp-empty-shopify' style='display:none'>" +
                      __("Nothing in this view.") + "</div></div>" +
                      (message.total_rows > rows.length
                          ? "<p class='text-muted'>" + __("Showing {0} of {1} variants.",
                              [rows.length, message.total_rows]) + "</p>" : "")
                    : "<div class='ec-sp-empty'>" + __("No Shopify products found.") + "</div>") +
                "</div>" +
                "<div class='ec-sp-erp' style='display:none'>" +
                "<p class='text-muted'>" + __("Stock items with no Shopify mapping. " +
                    "Push creates Shopify drafts at price 0.00; set the online price there.") + "</p>" +
                (erpOnly.length
                    ? "<div class='ec-sp-wrap'><table><thead><tr><th style='width:34px'></th><th>" +
                      __("Item code (SKU)") + "</th><th>" + __("Item name") +
                      "</th></tr></thead><tbody>" + erpBody + "</tbody></table></div>" +
                      "<div style='margin-top:8px'>" +
                      "<button type='button' class='btn btn-primary btn-sm ec-push-erp'>" +
                      __("Push selected to Shopify (draft)") + "</button></div>"
                    : "<div class='ec-sp-empty'>" + __("Every stock item is mapped.") + "</div>") +
                "</div></div>");

            const count = () => box.find(".ec-count").text(
                box.find("input.ec-shopify-variant:checked").length + " " + __("Shopify rows selected") +
                " · " + box.find("input.ec-erp-item:checked").length + " " + __("ERP items selected"));
            box.off("change.ec-products").on(
                "change.ec-products", "input.ec-shopify-variant, input.ec-erp-item", count);
            count();
            box.find(".ec-sp-tab").on("click", function () {
                filter = this.dataset.filter;
                closeSearch();
                applyFilter();
            });
            applyFilter();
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
                        __("Search and click an existing ERP item in every selected row first."));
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
