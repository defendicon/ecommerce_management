(() => {
    const purposes = {
        receipt_account: __("Cash or bank receipt"),
        booking_account: __("Courier charges or clearing"),
        income_wh_account: __("Income tax withheld"),
        sales_wh_account: __("Sales tax withheld"),
        rounding_account: __("Cash rounding difference")
    };

    function ledgerQuery(company, key) {
        return {filters: {
            company, is_group: 0, disabled: 0, account_currency: "PKR",
            ...(key === "receipt_account" ? {account_type: ["in", ["Cash", "Bank"]]} : {})
        }};
    }

    function setupAccount(frm) {
        const company = frm.doc.company;
        if (!company) return frappe.msgprint(__("Choose a company first."));
        const keys = Object.keys(purposes);
        const canCreate = frappe.model.can_create("Account");
        const creating = () => dialog.get_value("mode") === "Create new";
        const key = () => dialog.get_value("purpose");
        const clearNew = () => {
            for (const field of ["account_name", "account_number", "parent_account", "kind"]) {
                dialog.set_value(field, "");
            }
        };
        const dialog = new frappe.ui.Dialog({
            title: __("Account Setup"),
            fields: [
                {fieldname: "company", fieldtype: "Data", label: __("Company"), read_only: 1, default: company},
                {fieldname: "purpose", fieldtype: "Select", label: __("Use account for"), reqd: 1,
                    options: keys.map(value => ({value, label: purposes[value]})), default: keys[0],
                    onchange() {
                        dialog.set_value("existing", frm.doc[key()] || "");
                        clearNew();
                    }},
                {fieldname: "mode", fieldtype: "Select", label: __("Action"),
                    options: canCreate ? "Use existing\nCreate new" : "Use existing", default: "Use existing"},
                {fieldname: "existing", fieldtype: "Link", options: "Account", label: __("Existing account"),
                    default: frm.doc.receipt_account || "", only_select: 1,
                    get_query: () => ledgerQuery(company, key()),
                    depends_on: "eval:doc.mode=='Use existing'"},
                {fieldname: "new_section", fieldtype: "Section Break", label: __("New ledger"),
                    depends_on: "eval:doc.mode=='Create new'"},
                {fieldname: "parent_account", fieldtype: "Link", options: "Account",
                    label: __("Parent group"), only_select: 1,
                    get_query: () => ({filters: {company, is_group: 1, disabled: 0}})},
                {fieldname: "account_name", fieldtype: "Data", label: __("Account name")},
                {fieldname: "account_number", fieldtype: "Data", label: __("Account number (optional)")},
                {fieldname: "kind", fieldtype: "Select", label: __("Account type"),
                    options: "\nCash\nBank\nExpense Account\nTax\nTemporary",
                    description: __("Choose Cash or Bank for receipts. For deductions choose an appropriate type or leave blank.")}
            ],
            primary_action_label: __("Apply to settings"),
            primary_action(values) {
                const field = values.purpose;
                const apply = async name => {
                    await frm.set_value(field, name);
                    dialog.hide();
                    frappe.show_alert({message: __("Account selected. Save EC Settings to keep the mapping."), indicator: "blue"});
                };
                if (!creating()) {
                    if (!values.existing) return frappe.msgprint(__("Select an existing ledger."));
                    return apply(values.existing);
                }
                const label = (values.account_name || "").trim();
                if (!canCreate || !label || !values.parent_account) {
                    return frappe.msgprint(__("Account creation permission, a name and a parent group are required."));
                }
                if ((field === "receipt_account") !== ["Cash", "Bank"].includes(values.kind)) {
                    return frappe.msgprint(__("Use Cash or Bank only for the receipt account. Choose a different type for deductions."));
                }
                const doc = {doctype: "Account", company, is_group: 0, account_currency: "PKR",
                    parent_account: values.parent_account, account_name: label,
                    account_number: (values.account_number || "").trim(), account_type: values.kind || ""};
                const details = [company, doc.parent_account, doc.account_number, label, doc.account_type, "PKR"]
                    .filter(Boolean).map(x => frappe.utils.escape_html(x)).join(" / ");
                frappe.confirm(__("Create this ledger now? It will remain even if you discard settings.") +
                    "<br><b>" + details + "</b>", async () => {
                    const button = dialog.get_primary_btn();
                    button.prop("disabled", true);
                    try {
                        const result = await frappe.call({method: "frappe.client.insert", args: {doc}, freeze: true});
                        await apply(result.message.name);
                    } finally {
                        button.prop("disabled", false);
                    }
                });
            }
        });
        dialog.show();
    }

    frappe.ui.form.on("EC Settings", {
        setup(frm) {
            frm.set_query("default_courier", () => ({filters: {enabled: 1}}));
            for (const field of Object.keys(purposes)) {
                frm.set_query(field, () => ledgerQuery(frm.doc.company, field));
            }
            frm.set_query("cost_center", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0}}));
            frm.set_query("customer", () => ({filters: {disabled: 0}}));
            frm.set_query("shipping_item", () => ({filters: {disabled: 0}}));
            frm.set_query("fallback_item", () => ({filters: {disabled: 0}}));
            frm.set_query("dispatch_warehouse", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0}}));
        },
        refresh(frm) {
            if (frm.perm[0].write) frm.add_custom_button(__("Account Setup"), () => setupAccount(frm), __("Ecommerce"));
        }
    });
})();
