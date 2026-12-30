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
            if self.booking_journal:
                frappe.throw("Historical imports cannot allocate a journal.")
            self.status = "Delivered"
            self.sync_error = self.return_received = 0
            return
        sale = frappe.get_doc("Sales Invoice", self.invoice)
        sale.check_permission("read")
        settings = frappe.get_single("EC Settings")
        # A draft invoice is allowed only for dispatch-created shipments
        # (invoice_on_dispatch off); settlement still requires a submitted sale.
        draft_dispatch = sale.docstatus == 0 and self.get("sales_order")
        if ((sale.docstatus != 1 and not draft_dispatch) or sale.is_return or sale.currency != "PKR"
                or sale.company != settings.company or sale.customer != settings.customer
                or not self.tracking or sale.custom_ec_cn != self.tracking):
            frappe.throw("Match the tracking number and configured PKR sale.")
        money(self.cod)
        money(self.fee)
        old = self.get_doc_before_save()
        if old and any(old.get(k) != self.get(k) for k in
                       ("booking_journal", "courier", "tracking", "invoice", "terms", "fee", "cod", "booking_date",
                        "sales_order", "delivery_note")):
            frappe.throw("Booking details are locked after creation.")
        if self.is_new():
            if self.terms == "Already Accounted":
                self._check_journal(settings)
            elif self.booking_journal:
                frappe.throw("Only previously accounted fees can reference a journal.")
        for key in ("status", "checked_at", "sync_error"):
            self.set(key, old.get(key) if old else (0 if key == "sync_error" else None))
        if self.return_received and not (self.condition_notes or "").strip():
            frappe.throw("Record physical return inspection notes.")
        if old and old.return_received and not self.return_received:
            frappe.throw("Physical receipt cannot be cleared here.")

    def _check_journal(self, settings):
        from ecommerce_management.journal import check_fee

        if not self.booking_journal:
            frappe.throw("Select the original booking Journal Entry.")
        journal = frappe.get_doc("Journal Entry", self.booking_journal, for_update=True)
        journal.check_permission("read")
        ledger = frappe.db.get_value("EC Courier", self.courier, "booking_account")
        if not ledger and self.courier == "PostEx":
            ledger = settings.booking_account
        shipment = frappe.qb.DocType("EC Shipment")
        linked = (frappe.qb.from_(shipment).select(shipment.fee)
                  .where(shipment.booking_journal == journal.name).for_update().run())
        try:
            check_fee(journal, settings.company, ledger, self.fee, [row[0] for row in linked])
        except ValueError as error:
            frappe.throw(str(error))

    def on_trash(self):
        # Direct deletion (list/form) gets the same safety guard as the
        # cancellation cascade: settled/final shipments are never deleted.
        from ecommerce_management.dispatch import assert_shipment_deletable
        assert_shipment_deletable(self)
