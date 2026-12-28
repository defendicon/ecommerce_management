import frappe
from frappe.model.document import Document
from ecommerce_management.review import money


class ECShipment(Document):
    def validate(self):
        from ecommerce_management.archive import IMPORT_CONTEXT
        if self.is_new() and not frappe.db.exists("EC Courier", {"name": self.courier, "enabled": 1}):
            frappe.throw("Choose an enabled courier.")
        old = self.get_doc_before_save()
        if old and old.get("historical_review"):
            frappe.throw("Archived shipments cannot be edited.")
        if self.get("historical_review") or self.terms == "Historical":
            if (self.courier != "PostEx" or not self.is_new() or self.flags.get("archive_token") is not IMPORT_CONTEXT
                    or not self.historical_review or self.terms != "Historical"):
                frappe.throw("Use the historical comparison to archive a verified delivery.")
            self.status = "Delivered"
            self.sync_error = self.return_received = 0
            return
        sale = frappe.get_doc("Sales Invoice", self.invoice)
        sale.check_permission("read")
        settings = frappe.get_single("EC Settings")
        if (sale.docstatus != 1 or sale.is_return or sale.currency != "PKR"
                or sale.company != settings.company or sale.customer != settings.customer
                or not self.tracking or sale.custom_ec_cn != self.tracking):
            frappe.throw("Match the tracking number and configured PKR sale.")
        money(self.cod)
        money(self.fee)
        old = self.get_doc_before_save()
        if old and any(old.get(k) != self.get(k) for k in
                       ("courier", "tracking", "invoice", "terms", "fee", "cod", "booking_date")):
            frappe.throw("Booking details are locked after creation.")
        for key in ("status", "checked_at", "sync_error"):
            self.set(key, old.get(key) if old else (0 if key == "sync_error" else None))
        if self.return_received and not (self.condition_notes or "").strip():
            frappe.throw("Record physical return inspection notes.")
        if old and old.return_received and not self.return_received:
            frappe.throw("Physical receipt cannot be cleared here.")
