from collections import Counter
from io import BytesIO
from zipfile import ZipFile

import frappe
from frappe.model.document import Document
from ecommerce_management.review import bookings, money


class ECBookingReview(Document):
    def _rows(self, *, contacts=False):
        if self.courier != "PostEx":
            frappe.throw("This spreadsheet format supports PostEx only.")
        file = frappe.get_doc("File", {"file_url": self.statement})
        file.check_permission("read")
        if not file.is_private or not file.file_name.lower().endswith(".xlsx") or file.file_size > 5000000:
            frappe.throw("Attach a private XLSX up to 5 MB.")
        stream = BytesIO(file.get_content())
        with ZipFile(stream) as archive:
            if sum(i.file_size for i in archive.infolist()) > 30000000:
                frappe.throw("Workbook too large.")
        rows = bookings(stream, contacts=contacts)
        if not rows or len(rows) > 5000:
            frappe.throw("Use 1 to 5000 bookings per review.")
        return rows

    def validate(self):
        rows = self._rows()
        shipments = frappe.get_list("EC Shipment", filters={"courier": self.courier, "name": ["in", list(rows)]},
                                    fields=["name", "status", "fee", "cod"],
                                    limit_page_length=len(rows))
        known = {item.name: item for item in shipments}
        from ecommerce_management.bulk import invoice_summary
        from ecommerce_management.legacy import as_day

        cfg = frappe.get_single("EC Settings")
        matches = {}
        dates = [as_day(r["date"]) for r in rows.values()]
        if cfg.company and cfg.customer and all(
                str(r["shipper"]).strip().casefold() == cfg.company.strip().casefold() for r in rows.values()):
            fields = ["name", "posting_date", "grand_total", "custom_ec_cn"]
            if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
                fields.append("custom_cn_number")
            sales = frappe.get_list("Sales Invoice", fields=fields, filters={
                "company": cfg.company, "customer": cfg.customer, "docstatus": 1, "is_return": 0,
                "currency": "PKR", "posting_date": ["between", [min(dates), max(dates)]]},
                limit_page_length=5001)
            if len(sales) <= 5000:
                matches = invoice_summary(sales, rows)
        counts, issues = Counter(), []
        for cn, row in rows.items():
            counts[row["status"]] += 1
            item = known.get(cn)
            diff = [matches.get(cn, "unmatched") + " · no shipment"] if not item else [
                k for k in ("status", "fee", "cod")
                if row[k] != (item.status if k == "status" else money(item.get(k)))]
            if diff:
                issues.append(f"{cn} | {row['status']} | {row['reason'] or '-'} | {', '.join(diff)}")
        delivered = [r["cod"] for r in rows.values() if r["status"] == "Delivered" and r["cod"]]
        self.summary = "\n".join([f"{s}: {n}" for s, n in counts.items()] + [
            f"Invoice candidates by CN, date and COD: {len(matches)} (review short references)",
            f"Positive delivered COD: {len(delivered)} / PKR {sum(delivered)}",
            f"Charges: PKR {sum(r['fee'] for r in rows.values())}", f"Exceptions: {len(issues)}"])
        self.exceptions = "\n".join(issues)


@frappe.whitelist(methods=["POST"])
def historical_preview(review, from_date, to_date):
    matches, rows = _comparison(review, from_date, to_date)
    for line in matches:
        if line["cn"]:
            line["fee"] = str(rows[line["cn"]]["fee"])
    return matches


def _comparison(review, from_date, to_date):
    from ecommerce_management.legacy import as_day, compare

    if not isinstance(review, str) or not review:
        frappe.throw("Select a saved booking review.")
    doc = frappe.get_doc("EC Booking Review", review)
    doc.check_permission("read")
    cfg = frappe.get_single("EC Settings")
    if not cfg.company or not cfg.customer:
        frappe.throw("Complete EC Settings first.")
    start, end = as_day(from_date), as_day(to_date)
    if start > end:
        frappe.throw("Check the invoice date range.")
    rows = doc._rows()
    if any(str(r["shipper"]).strip().casefold() != cfg.company.strip().casefold() for r in rows.values()):
        frappe.throw("Statement shipper must match the configured company.")
    fields = ["name", "posting_date", "grand_total", "custom_ec_cn", "outstanding_amount"]
    if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
        fields.append("custom_cn_number")
    sales = frappe.get_list("Sales Invoice", filters={
        "company": cfg.company, "customer": cfg.customer, "docstatus": 1, "is_return": 0,
        "currency": "PKR", "posting_date": ["between", [start, end]]
    }, fields=fields, order_by="posting_date desc, name desc", limit_page_length=1001)
    if len(sales) > 1000:
        frappe.throw("Reduce the date range to 1,000 invoices or fewer.")
    matches = compare(sales, rows)
    if sales:
        existing = frappe.get_list("EC Shipment", fields=["invoice", "tracking"],
            or_filters={"invoice": ["in", [s.name for s in sales]], "tracking": ["in", list(rows)]},
            limit_page_length=0)
        invoices = {s.invoice for s in existing}
        numbers = {s.tracking for s in existing}
        balances = {s.name: s.outstanding_amount for s in sales}
        for item in matches:
            item["open_balance"] = bool(balances[item["invoice"]])
            if item["invoice"] in invoices or item["cn"] in numbers:
                item["issue"] = "Shipment already exists"
    return matches, rows


@frappe.whitelist(methods=["POST"])
def archive_selected(review, from_date, to_date, selected):
    from ecommerce_management.archive import IMPORT_CONTEXT, plan, recheck

    frappe.only_for(["Accounts Manager", "System Manager"])
    frappe.has_permission("EC Shipment", ptype="create", throw=True)
    if not frappe.get_meta("EC Shipment").has_field("historical_review"):
        frappe.throw("Update EC Shipment schema first.")
    matches, rows = _comparison(review, from_date, to_date)
    cfg = frappe.get_single("EC Settings")
    try:
        batch = plan(matches, rows, frappe.parse_json(selected))
        for row in batch:
            sale = frappe.get_doc("Sales Invoice", row["invoice"], for_update=True)
            sale.check_permission("read")
            recheck(sale, cfg, row, rows)
    except ValueError as error:
        frappe.throw(str(error))
    for row in batch:
        doc = frappe.new_doc("EC Shipment")
        doc.update(row)
        doc.courier = "PostEx"
        doc.historical_review = review
        doc.flags.archive_token = IMPORT_CONTEXT
        doc.insert()
    return len(batch)
