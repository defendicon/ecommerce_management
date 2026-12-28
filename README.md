# Ecommerce Management • 0.3.9

Development build for ERPNext and Frappe v16. **Staging only.** COD posting and automated tracking default to off. With Enable COD Payment Posting checked in EC Settings, submitting an EC Settlement creates and submits an actual Payment Entry. No automatic production deployment. The unit suite uses a fake ERP and mocked HTTP. A real PKR bench round trip and merchant tracking test are pending.

## 0.3.9 historical tracking differences

For a delivered, zero-balance sale with a unique five-digit legacy reference and
a positive COD differing by exactly PKR 1, a manager can verify the original slip
and link the full CN individually. Booking must be within zero to three days.
The invoice comment records the evidence reference and both amounts. Linked
differences remain visible in Needs Review under Linked variance. No amount
is adjusted, netted, archived or made eligible for payment by this action.

## 0.3.8 linked booking delays

Delivered rows with a saved full CN and matching COD leave Needs Review when a
one to three day delay is the only difference. They remain under Linked with the
delay visible. Matched still requires the same date. No accounting, archive or
settlement rules change.

## 0.3.7 review filters

Linked counts full CNs saved on visible submitted invoices. Matched checks reference,
date and COD and may include unverified short references. Neither establishes receipt
of funds. Needs Review groups each exception under one primary reason. Amount takes
priority when both date and amount differ. Select an invoice number to inspect the sale.
Payment Pending shows visible invoice balances separately from statement COD. The
Returns tab distinguishes origin transfers from courier returns and shows the physical
receipt flag only when a corresponding PostEx shipment exists.

## 0.3.6 bulk invoice linking

Managers can select up to 50 delivered parcels with matching dates, amounts and unique
five-digit invoice references. Bulk Link uses the entire comparison, independent of
the current tab or search. Review the slips before confirming. The server rechecks
every selected row before saving full tracking numbers and comments in one request.
Partial balances, mismatches, already linked sales and existing shipments are excluded.
No archive, shipment, stock movement or payment is created.

## 0.3.4 parcel review

Reload EC Booking Review, clear the site cache and restart after updating the code.
Open a saved private PostEx review to see the parcel tabs. Review uses accessible
submitted invoices for the configured customer. The initial invoice window starts
three days before the earliest booking and ends on the last booking. Adjust Invoice
dates to reproduce a historical comparison. Excluded Invoices explains filters for
visible records only. Searches and tab counts operate on the entire statement.

A matching five-digit suffix requires original slip verification. Delays up to
three days and missing-CN suggestions never relax archive or settlement rules.
Missing Invoices means delivered without a matching reference in scope. Payment
Pending flags open balances for investigation, including differences. Returns
includes origin transfers and does not establish physical receipt.

Link invoice is a manager action after checking the original slip. It writes only
the full tracking field and an audit comment on a permitted submitted sale. It
requires matching COD, a booking within zero to three days of invoicing, no prior
shipment and no conflicting CN. Contact details are read from the private file on
demand. The last saved summary is a snapshot. Refresh to update the live tabs.

## 0.3.2 bulk slips and voucher drafts

Create sales invoices first. On the EC Shipment list choose Bulk Slips and select one
courier, date and terms. Paste up to 100 tab-separated rows of invoice ID, full CN and
fee without headers. A saved private PostEx EC Booking Review supplies dates and fees
if you paste only invoice ID and full CN. Verify COD on every row before confirming.
An invalid row stops the entire batch. Use the individual form for previously expensed
fees, partial payments or exceptions. Bulk booking creates locked shipments.

Saving a booking review suggests invoice references for matching dates and COD amounts.
Short reference suggestions never write an invoice. Managers can use Match Deliveries
to compare and confirm up to 50 exact shipment matches at once. Recheck the statement
date and actual delivery status before confirming. Review returns separately.

On EC Settlement paste only CNs listed on the payout voucher. Configure optional
percentage defaults on EC Courier or enter them on the draft. Verify both rates
and amounts against the voucher. Each tax is rounded to paisas on the gross total.
Enter the actual handwritten cutting once if no breakdown exists. Save to calculate
the net and difference. Unallocated totals are draft only and leave shipment balances
unchanged. The booking spreadsheet cannot prove payment, deductions or tax rates.

## 0.3.1 previously recorded courier fees

Use Already Accounted only after checking the booking slip and the submitted Journal Entry
against the actual courier payment. The reference is locked with the shipment. The fee
stays visible but cannot be deducted again. COD collection remains independent.
The reference check limits linked fees to the recorded net debit on the configured
booking account. A matching total alone cannot identify a parcel or prove payment.

## 0.3.0 manual courier selection

Choose the courier on Book Shipment. Use the same courier on the settlement.
PostEx and TCS are created automatically. Additional couriers support manual delivery
verification and physical returns. Set a default in EC Settings. A tracking number
must still be unique across couriers and each invoice can have one shipment.
Keep posting and sync off for draft review. Only PostEx supports spreadsheet review.
Each courier can override the shared receipt account. Before posting deductions for
other couriers, choose the applicable accounts on EC Courier. Only PostEx falls back
to deduction accounts from EC Settings.

Back up and migrate before use. Migration labels existing unassigned EC shipments,
reviews and settlements as PostEx. Check this assumption before upgrading.
Existing invoice values and payment amounts are unchanged. Test two invoices with
different couriers, filter COD Overview and verify mixed settlement lines are rejected.

## Operator workflow

1. On a disposable site, configure **EC Settings** for one PKR company, online customer, cash or bank account, cost center and separate accountant-approved withholding and booking accounts. Accounts Managers and System Managers can configure and submit, subject to native permissions. Accounts Users can prepare drafts. Grant access only to staff authorized for this company's shipments.
2. Create a manual Sales Invoice with Shopify order, buyer and phone. The CN is optional at invoice submission. Use **Book Shipment** from the submitted sale, verify the amount, booking date and fee, then choose Credit or Paid at booking. One CN per sale. Booking terms and amounts lock on save. Zero COD shipments are excluded from collection.
3. From **EC Booking Review**, attach a private PostEx XLSX. Save for a read-only comparison of status, fee and COD by CN. Each review covers the active worksheet. An exception does not change a shipment or post a receipt. Check the shipper and dates before using a statement.
4. Use **Check PostEx Status** on the invoice or have a manager confirm delivery from evidence on the shipment. The optional hourly job checks up to 20 least-recently checked shipments. Verify the merchant GET path on api.postex.pk and the statusCode/dist response with your merchant. Set postex_tracking_path (ending in /{cn}) and postex_token only in private site configuration. Keep sync off until tested. Tracking never marks an invoice paid.
5. Use **EC COD Overview** for outstanding COD and open fees. In **EC Settlement** enter courier Payment ID, payment date and actual receipt. Paste delivered CNs and enter the voucher's two withholding amounts in PKR. Allocate handwritten cutting separately by credit booking CN, including prior or returned parcels if applicable. A booking charge may be split across vouchers. A single voucher must use one customer and receivable ledger. Partial COD receipts are blocked.
6. Save and verify the draft. Only a positive exact match can be submitted. Submission allocates gross amounts to invoices and debits net cash and deductions. The booking balance is an operational record. No expense or payable posts at booking. Use an expense account only for fees not already expensed. Previously accrued charges require accountant-approved clearing and separate reconciliation. Never expense the same charge twice. Cancel through EC Settlement to reverse the linked receipt.
7. A courier return status alone does not restore stock. Inspect the physical parcel and record condition notes and receipt. **Draft Sales Return** opens ERPNext's native form. Check quantities, original stock movement, destination warehouse, damaged items and any previous credit before submitting. Handle refunds and stock-only returns separately.

## Verification

Run from the repository root with openpyxl installed.

    python -m unittest discover -s tests -v
    python -m ecommerce_management.review /private/path/bookings.xlsx

On an isolated v16 bench with ERPNext and no outbound integrations, install the app on a disposable test site and migrate. Use synthetic data. Check role permissions and create two delivered PKR sales of 500 each plus a credit booking with an unused fee of 180. Prepare a draft for 780 received, withholding of 20 each and cutting of 180. On this disposable site only, enable COD payment posting in EC Settings. Enable allow_tests and set ec_disposable_site to the exact test site name in its local config. Run the opt-in test with the saved draft ID.

    bench --site TEST_SITE execute ecommerce_management.staging.round_trip --kwargs '{"draft":"DRAFT_ID"}'

This exercises real submission, GL totals, invoice outstanding and cancellation under a savepoint. Use a disposable site because integrations and other external effects cannot be rolled back. Remove test configuration afterwards. Also test duplicate submissions from separate sessions, denied roles, return stock, XLSX exceptions and merchant status changes before rollout.

Keep personal data, statements, credentials and site configurations outside version control.

## Account Setup

Choose the company, customer and cost center in EC Settings. Use Account Setup for each
receipt, courier, income withholding and sales withholding account. Use existing is the
default. Creating a new PKR ledger requires native Account creation permission, an active
parent group and explicit confirmation. The new Account is saved immediately. Save the
settings separately to apply its mapping. Reuse existing accounts where suitable.
Do not infer tax treatment or prior invoice allocation from a payment total alone.
Setup never posts a voucher or changes past payments.

## Invoice and CN review

For the configured online customer, Sales Invoice offers E-Commerce Details.
Apply to invoice changes the form only. Save it before creating a shipment.
On EC Settlement choose a posting date and Paste or Scan CNs. Review up to 200
tracking numbers per batch. Only eligible rows are added after confirmation.
The preview does not write to the database. Save and submit recheck eligibility.

## Buyer history and delivery confirmation

Use the two-column E-Commerce Details dialog on a configured online invoice.
Buyer History checks common full Pakistani mobile formats on up to 50 matching
submitted PKR sales visible to the user. It cannot infer missing historical phone numbers.
The app leaves unrelated CN fields unchanged. Apply to invoice edits the form only.

On the EC Shipment list, Accounts Managers and System Managers can select 1–50 shipments,
choose Verify Deliveries, enter a common evidence reference and review the CNs before confirmation.
Confirmation writes delivery status and an audit comment, with no payment or stock entry.
Use only for shipments confirmed delivered by the courier. A blocked row prevents the batch.

## 0.2.5 booking upgrade

After updating the code, run bench --site SITE execute ecommerce_management.setup.install
to refresh the existing Sales Invoice fields, then clear cache and restart the bench.
Only the tracking number, courier fee and booking terms are marked editable after submission
among the six app fields. Existing shipments lock those values. The older unrelated CN field
is untouched. A full migration also calls the setup hook.

Book Shipment records a courier slip locally. It does not create a booking at PostEx.
Requires invoice write and EC Shipment create/read rights. Verify the default Credit or choose
Paid at booking. Confirm the courier's actual charges and COD. The request saves invoice metadata
and creates one shipment in a single transaction. A non-zero COD must match full outstanding.
A linked shipment opens with View Shipment. Settled means a submitted EC Settlement exists and the
invoice has no outstanding balance. Invoice cleared can also reflect other payment adjustments.

## 0.2.6 historical invoice comparison

Save a private courier statement in EC Booking Review. Choose Compare Historical Invoices
and specify the invoice date range. The shipper must match the company. This read-only
view compares submitted online PKR sales visible to the user, using the app CN first,
then the optional custom_cn_number. A five-digit suffix is checked for ambiguity within
the statement and selected invoices. Check all suggested matches against original evidence.
No invoice edits, shipment imports, payment allocations or ledger postings occur in preview.

## 0.2.7 historical archive

Reload the EC Shipment DocType when upgrading. Managers with create permission can
select up to 100 confirmed rows after comparison. Only exact, delivered, cleared
invoice matches are eligible. Verify collection and fee evidence before selecting.
The server rechecks the statement and locked sales, and existing unique constraints
prevent duplicate shipments. The archive creates locked EC Shipment records with
the source review link. It leaves invoice fields and ledger entries unchanged.
These records occupy their invoice and tracking numbers and are excluded from
settlement, fee allocation and automatic status polling. There is no automatic undo.
An open invoice stays visible in comparison but cannot be archived.
