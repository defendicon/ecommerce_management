from collections import Counter
from io import BytesIO
from zipfile import ZipFile

import frappe
from frappe.model.document import Document
from ecommerce_management.review import bookings, money


class ECBookingReview(Document):
    def validate(self):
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
