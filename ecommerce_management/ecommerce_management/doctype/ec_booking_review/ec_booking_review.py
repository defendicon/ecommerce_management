from collections import Counter
from io import BytesIO
from zipfile import ZipFile

import frappe
from frappe.model.document import Document
from ecommerce_management.review import bookings, money


class ECBookingReview(Document):
    def _rows(self):
        file = frappe.get_doc("File", {"file_url": self.statement})
        file.check_permission("read")
        if not file.is_private or not file.file_name.lower().endswith(".xlsx") or file.file_size > 5000000:
            frappe.throw("Attach a private XLSX up to 5 MB.")
        stream = BytesIO(file.get_content())
        with ZipFile(stream) as archive:
            if sum(i.file_size for i in archive.infolist()) > 30000000:
                frappe.throw("Workbook too large.")
        rows = bookings(stream)
        if not rows or len(rows) > 5000:
            frappe.throw("Use 1 to 5000 bookings per review.")
        return rows

    def validate(self):
        rows = self._rows()
        shipments = frappe.get_list("EC Shipment", filters={"name": ["in", list(rows)]},
                                    fields=["name", "status", "fee", "cod"],
                                    limit_page_length=len(rows))
        known = {item.name: item for item in shipments}
        counts, issues = Counter(), []
        for cn, row in rows.items():
            counts[row["status"]] += 1
            item = known.get(cn)
            diff = ["unmatched"] if not item else [
                k for k in ("status", "fee", "cod")
                if row[k] != (item.status if k == "status" else money(item.get(k)))]
            if diff:
                issues.append(f"{cn} | {row['status']} | {row['reason'] or '-'} | {', '.join(diff)}")
        delivered = [r["cod"] for r in rows.values() if r["status"] == "Delivered" and r["cod"]]
        self.summary = "\n".join([f"{s}: {n}" for s, n in counts.items()] + [
            f"Positive delivered COD: {len(delivered)} / PKR {sum(delivered)}",
            f"Charges: PKR {sum(r['fee'] for r in rows.values())}", f"Exceptions: {len(issues)}"])
        self.exceptions = "\n".join(issues)


@frappe.whitelist(methods=["POST"])
def historical_preview(review, from_date, to_date):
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
    fields = ["name", "posting_date", "grand_total", "custom_ec_cn"]
    if frappe.get_meta("Sales Invoice").has_field("custom_cn_number"):
        fields.append("custom_cn_number")
    sales = frappe.get_list("Sales Invoice", filters={
        "company": cfg.company, "customer": cfg.customer, "docstatus": 1, "is_return": 0,
        "currency": "PKR", "posting_date": ["between", [start, end]]
    }, fields=fields, order_by="posting_date desc, name desc", limit_page_length=1001)
    if len(sales) > 1000:
        frappe.throw("Reduce the date range to 1,000 invoices or fewer.")
    return compare(sales, rows)
