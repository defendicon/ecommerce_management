frappe.query_reports["EC COD Overview"] = {
    filters: [{fieldname: "courier", fieldtype: "Link", options: "EC Courier", label: __("Courier")}],
    // Same badge language as the dialogs: green done, amber waiting,
    // red problem, grey historical/neutral.
    formatter(value, row, column, data, default_formatter) {
        const text = default_formatter(value, row, column, data);
        if (!value || !["status", "review"].includes(column.fieldname)) return text;
        const v = String(value);
        const tone = /delivered|cleared|inspected/i.test(v) ? "green"
            : /return|check|sync|error/i.test(v) ? "red"
            : /awaiting|pending|transit|zero/i.test(v) ? "amber" : "grey";
        return "<span class='ec-badge ec-badge-" + tone + "'>" +
            frappe.utils.escape_html(v) + "</span>";
    }
};
