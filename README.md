# Ecommerce Management • 0.4.0

Development build for ERPNext and Frappe v16. **Staging only.** COD posting and automated tracking default to off. With Enable COD Payment Posting checked in EC Settings, submitting an EC Settlement creates and submits an actual Payment Entry. No automatic production deployment. The unit suite uses a fake ERP and mocked HTTP. The Shopify orders dialog has been verified against a live store; a full PKR bench round trip through dispatch and payout posting, and a merchant tracking test, are still pending. For the complete installation and Shopify connection walkthrough, see [docs/SETUP.md](docs/SETUP.md).

## 0.4.0 Shopify-to-payout redesign

The flow now starts at the Shopify order instead of a manual invoice:

1. **Shopify orders dialog.** On the Sales Order list choose **Shopify Orders** to see open, unfulfilled orders (newest first) with buyer, phone, city, items and total. Orders already imported are badged and cannot be imported again. Orders created before the EC Settings **Shopify Cutover Date** (or the latest Historical Clearance cutover date when the setting is empty) are badged **Old — before cutover**, muted and counted under an **Old** tab; importing one needs an explicit second confirmation in the dialog and is rejected server-side without it, so pre-cutover orders that are still open in Shopify are never imported silently — fulfil/archive them in Shopify instead. Confirm with the buyer on WhatsApp first, then select and import: each order becomes a submitted Sales Order against the configured Shopify customer, with buyer name, phone, address and Shopify order ID/name on custom fields. Amounts are re-fetched from Shopify at import, never taken from the browser. Line items map by SKU to the Item code, then by linked Shopify variant ID (for older orders that still carry an empty SKU); set a fallback item in EC Settings or the import stops and names the missing SKU. Shipping charges need a shipping item in EC Settings. Orders whose ERP total differs from the Shopify total by more than PKR 1 are rejected so tax/discount setup mistakes surface before dispatch.
2. **Product sync by SKU.** On the Item list choose **Shopify Products** for a preview of every Shopify variant classified against ERP: mapped (name differences flagged; price differences are expected and ignored), missing in ERP, empty SKU (with an editable suggested SKU), duplicate SKU or conflict — plus ERP stock items not on Shopify. The SKU is the shared identity (Shopify variant SKU = ERP Item code); names change only for selected rows in the direction you run, and nothing is deleted. **Prices never sync in either direction** — online and retail prices differ, so a Shopify price appears only on imported Sales Order/invoice lines and is never saved to the Item master, and the ERP retail price is never pushed to Shopify (new Shopify products are drafts with price 0.00; set the online price before publishing). **Create in ERP** creates stock Items (group from EC Settings Default Item Group) and, for empty-SKU variants, writes the confirmed SKU back to Shopify first. When a product already exists on both sides under a different ERP code, search for the existing ERP Item by code or name in the row, click it, and **Link to ERP item** instead: nothing is created, the Shopify variant ID is stored on that Item, and order import uses it even if the SKU differs or is empty; optionally the row SKU is also written back to Shopify, and **Unlink** clears a stored link without deleting anything. **Push selected to Shopify** creates draft products from ERP items or updates mapped variants. Writing to Shopify needs the `write_products` scope; inventory quantities are not synced yet. See [docs/SETUP.md](docs/SETUP.md) section 5.
3. **Gift bundles.** A Shopify combo with free gifts (for example scrub + free bleach cream + sachets) expands on import using an **EC Product Bundle** recipe set on the **Shopify combo SKU** in ERPNext — no ERP Item is created for the combo, so combo items never pile up in the Item list. The single main component carries the full Shopify line price, gift components import at price 0 with multiplied quantities, so the COD total still equals the Shopify total and the Delivery Note deducts stock for main + gifts only. Product sync shows such variants as *Bundle mapped* and refuses to create combo items. See [docs/SETUP.md](docs/SETUP.md) section 6.
4. **Dispatch.** On a submitted Sales Order choose **Dispatch Order**, enter the courier, the PostEx slip/CN number, dispatch date, booking charges and COD. One transaction creates and submits the Delivery Note (stock out), creates the Sales Invoice (submitted, unless *Create Sales Invoice on Dispatch* is unchecked in EC Settings, in which case a draft invoice is created and must be submitted before settlement), and records the EC Shipment linked to Sales Order, Delivery Note and invoice. The CN is visible on the invoice, Sales Order and shipment. PostEx booking terms default to Credit. Duplicate dispatch and duplicate CN are rejected. The manual invoice-first **Book Shipment** flow still works. Cancelling the Sales Invoice, Delivery Note or Sales Order deletes the linked unsettled EC Shipment and clears the CN, so cancelled documents can be deleted and the order re-dispatched; settled/final shipments block cancellation with a clear message until the EC Settlement is reversed. The EC Shipment form also has a **Cancel / Delete Shipment** option in the three-dots menu for Accounts/System Managers (run `bench migrate` after updating so the delete permission applies).
5. **Booking file.** Upload the PostEx booking-detail XLSX as an EC Booking Review as before, then use **Apply Statuses to Shipments** to write Delivered / Return Submitted / Moved to Origin Branch / UnDelivered (and other) statuses onto matched shipments by full CN. Settled and physically returned parcels are never overwritten, final statuses never move backwards, COD mismatches are listed as exceptions, and file charges correct the booked fee only before any cutting has been allocated. **Create Payout Draft** then drafts an EC Settlement prefilled with delivered, unsettled, positive-COD collections and the withholding percentages configured on the EC Courier record (PostEx is seeded at 2% + 2%; each courier can have its own, including 0%), listing unmatched or mismatched rows as exceptions instead of including them.
6. **Weekly payout voucher.** On the draft settlement enter the voucher Payment ID, payout date, the handwritten lump cutting total and the cash actually received. The lump cutting is allocated oldest-first across unpaid credit booking charges of the same courier, including return, zero-COD and previous parcels not in the collections, generating individual cutting lines; it cannot exceed total open charges and cannot be combined with manual cutting lines. Withholding is calculated from the percentages on the draft, copied from EC Courier where each courier's own rates are set (PostEx seeded at 2% + 2%; verify against each voucher, and override the percentages on the settlement if a voucher differs; with calculation off for a courier, withholding amounts are entered manually). A cash difference within the EC Settings rounding tolerance (default PKR 5) posts explicitly to the rounding account; larger differences, or a difference with no rounding account configured, block posting. Example: gross PKR 17,992, withholding 359.84 + 359.84, lump cutting 3,800, expected 13,472.32, cash received 13,470 posts with PKR 2.32 rounding.

7. **Historical clearance and cutover.** For past parcels handled manually (missing ERP entries, walk-in or other-name entries), open the old booking file in EC Booking Review and choose **Historical Clearance**: paste the CNs from payout slips and set a cutover date. Every parcel is classified cleared or still open (delivered COD, return charges, zero-COD, in transit), cross-referenced to invoices/shipments already in ERP under any customer, with open-balance totals and a CN-level CSV export. **Archive cleared parcels** writes locked historical shipments only for cleared delivered parcels with a matched, fully paid invoice; parcels without an invoice stay in the clearance result only, and nothing posts to accounts or stock. See [docs/SETUP.md](docs/SETUP.md) section 8.

8. **Dashboard.** The workspace opens with a **Dashboard** shortcut
   (`/desk/ec-dashboard`): COD still to receive, COD collected this
   month, delivery charges open (returns included), pending dispatch,
   an 8-week delivered-vs-returns chart with COD collected, parcels by
   status, historical-clearance opening balances, booking-review
   exceptions, and recent shipments/settlements. Historical parcels
   never count; a fresh install shows zeros with setup hints. See
   [docs/SETUP.md](docs/SETUP.md) section 7.6.

### Shopify app setup (Dev Dashboard)

Since 1 January 2026 new custom apps are created in the Shopify Dev Dashboard, not in store admin, and there is no static Admin API token to copy:

1. Go to dev.shopify.com, choose **Apps → Create app → Start from Dev Dashboard**, and name the app.
2. Create a **Version**: keep the default app URL, add scopes `read_orders`, `read_customers`, `read_products` and `write_products` (add `read_all_orders` only if you need orders older than 60 days; `write_products` is required for SKU write-back and pushing ERP items to Shopify, while the read-only order flow works without it), then **Release** the version.
3. **Install** the app on the store and approve the permissions. After any later scope change, release a new version and install/approve again — releasing alone does not grant new scopes to an existing install.
4. **Protected customer data (required).** Orders contain buyer name, phone and address, so Shopify blocks them until the app is approved: in the app open **Settings → Access requests**, choose **Manage/Request access** next to **Protected customer data**, select **Customer data** with **Name, Email, Phone and Address**, give a reason (for example order fulfilment and COD delivery for your own store) and save. Custom apps are normally granted right away. Without this the orders dialog fails with HTTP 403 *"not approved to access REST endpoints with protected customer data"*.
5. Copy the app **Client ID** and **Client secret** into EC Settings (Shopify Store URL — the `*.myshopify.com` host, not a custom domain — Client ID, Client Secret). Never paste the secret into chat or email. The app exchanges the credentials for a short-lived access token (about 24 hours) and refreshes it automatically.
6. Legacy pre-2026 custom apps with a static `shpat_` token still work: leave Client ID/secret empty and put the token in *Shopify Access Token (Legacy)*.
7. Also set the shipping item, optional fallback item, default item group, dispatch warehouse and rounding account in EC Settings, then run **Shopify Products** sync from the Item list so Shopify SKUs and ERP Item codes match before importing orders.

The full step-by-step setup, daily flow and troubleshooting table are in [docs/SETUP.md](docs/SETUP.md).

### Upgrading to 0.4.0

Back up first, then update the code on this branch, run `bench --site SITE migrate`, clear cache (`bench --site SITE clear-cache`) and restart. Migration adds the EC Settings Shopify/rounding/default-item-group fields, the EC Product Bundle DocTypes (recipes keyed by Shopify combo SKU; the legacy combo-Item field is optional), Sales Order and Delivery Note links on EC Shipment, the rounding field on EC Settlement, the auto-allocated flag on EC Cutting Line, and Sales Order / Sales Invoice / Item custom fields (Item fields hold the linked Shopify product/variant IDs). Existing shipments, settlements and invoices are unchanged; PostEx withholding defaults (2% + 2%) are seeded only when the courier is first created; migrate never overwrites percentages you set on EC Courier, including calculate-tax off with 0% + 0%. Verify with `bench --site SITE execute ecommerce_management.setup.verify_install`. Keep COD posting off until the payout flow has been checked on a disposable site.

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

1. On a disposable site, configure **EC Settings** for one PKR company, the Shopify customer, cash or bank receipt account, cost center, accountant-approved withholding, booking and rounding accounts, Shopify store credentials, shipping/fallback items and dispatch warehouse. Accounts Managers and System Managers can configure and submit, subject to native permissions. Accounts Users can prepare drafts. Grant access only to staff authorized for this company's shipments.
2. When a Shopify order arrives, confirm it with the buyer on WhatsApp. On the Sales Order list choose **Shopify Orders**, select the confirmed order and import it as a submitted Sales Order. Fix any SKU, shipping-item or total mismatch the import reports; do not edit totals by hand to force an import.
3. Pack the parcel and book it with PostEx on credit. On the Sales Order choose **Dispatch Order** and enter the slip CN number, dispatch date, booking charges and COD. This submits the Delivery Note and invoice and records the shipment in one transaction. Manual invoices can still use **Book Shipment** from the submitted sale. One CN per sale; booking terms and amounts lock on save. Zero COD shipments are excluded from collection but their charges can still be cut.
4. When the PostEx booking-detail file arrives, attach it privately in **EC Booking Review**, save, then **Apply Statuses to Shipments**. Review every exception (unmatched CN, COD mismatch, final-status conflict) instead of forcing it. A courier return status alone does not restore stock: inspect the physical parcel, record condition notes and receipt, and use **Draft Sales Return** after checking quantities, warehouse and any previous credit.
5. When the weekly COD cash payout voucher arrives, use **Create Payout Draft** on the booking review (or start an EC Settlement manually and paste/scan the voucher CNs). Enter the Payment ID, payout date, handwritten lump cutting total and cash received. Check gross COD, both withholding amounts, the oldest-first cutting allocation and the expected net against the voucher before submitting. Only a positive expected receipt with an exact match, or a difference within the rounding tolerance with a rounding account configured, can post. Submission allocates gross amounts to invoices and debits net cash, withholding, booking charges and any rounding. No expense or payable posts at booking; never expense the same charge twice. Cancel through EC Settlement to reverse the linked receipt.
6. Use **EC COD Overview** for outstanding COD and open fees. **Check PostEx Status** on the invoice and the optional hourly job remain available; verify the merchant GET path on api.postex.pk and the statusCode/dist response with your merchant, set postex_tracking_path (ending in /{cn}) and postex_token only in private site configuration, and keep sync off until tested. Tracking never marks an invoice paid.

## Verification

Run from the repository root with openpyxl installed.

    python -m unittest discover -s tests -v

The staging-copy test needs more than 1 GiB free on TMPDIR; point TMPDIR at a roomy directory if /tmp is small.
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
