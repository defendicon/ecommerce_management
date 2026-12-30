# Ecommerce Management — Full Setup Guide

This guide takes a fresh ERPNext v16 site from installing the app to the
complete daily flow: product sync by SKU → Shopify order → WhatsApp
confirmation → Sales Order →
dispatch (Delivery Note + invoice + courier CN) → PostEx booking file →
weekly COD payout voucher with automatic cutting.

> **Staging first.** Keep **Enable COD Payment Posting** off in EC Settings
> until the whole flow has been checked on a disposable site. Submitting an
> EC Settlement with posting enabled creates and submits a real Payment Entry.

Every custom screen uses one layout language, in light and dark theme:
a one-line summary box at the top, filter tabs with counts, a grouped
action toolbar, and the same status badges everywhere — **green** done or
mapped, **blue** bundle/info, **amber** needs action, **red** problem,
**grey** neutral. The Ecommerce Management workspace shortcuts run in
flow order: Sales Orders → Products → Product Bundles → Shipments →
Booking Reviews → Settlements → COD Overview → Couriers → Settings.
After updating the app, run `bench migrate`, `bench clear-cache` and
`bench restart`, then hard-refresh the browser (**Ctrl+Shift+R**) so the
shared stylesheet and dialog scripts are not served from cache.

## 1. Install or upgrade the app

```sh
cd ~/frappe-bench/apps/ecommerce_management
git fetch origin
git checkout redesign-shopify-payout   # or the release branch you were given
git pull origin redesign-shopify-payout

cd ~/frappe-bench
bench --site YOUR_SITE backup --with-files
bench --site YOUR_SITE migrate
bench --site YOUR_SITE clear-cache
bench restart
bench --site YOUR_SITE execute ecommerce_management.setup.verify_install
```

Notes:

- If `git fetch origin` fails with *'origin' does not appear to be a git
  repository*, your bench remote has another name (often `upstream`). Check
  with `git remote -v` and use that name in the commands above.
- `verify_install` should report the app version, `schema: OK`, and your
  posting/sync switches. Posting `0` and sync `0` are the safe defaults.
- Always back up before migrating a production site.

## 2. ERPNext prerequisites

Create these in ERPNext before configuring the app:

| What | Why |
| --- | --- |
| Company (PKR) | The app supports one PKR company per site configuration. |
| Customer for Shopify orders | All imported orders are booked against this single customer; the real buyer name/phone/address are stored on custom fields. |
| Items / product sync | The SKU is the shared identity: Shopify variant SKU = ERP Item code. You do not have to type products twice — section 5 syncs them. Order lines map by SKU, then by linked Shopify variant ID. |
| Shipping item (non-stock/service) | Shopify shipping charges are added as a line with this item. |
| Fallback item (optional, non-stock) | Used for order lines whose SKU has no ERP Item. Leave empty if you prefer the import to stop and tell you the missing SKU. |
| Dispatch warehouse | Stock leaves from here on the Delivery Note. |
| Cash/bank receipt account | Where PostEx payout cash is received. |
| Withholding accounts | One for WH Income Tax, one for WH Sales Tax deductions. |
| Booking (courier charges) account | Delivery-charge cutting is deducted here. |
| Rounding account | Small cash differences (within tolerance) post here explicitly. |
| Cost center | Used on settlement deductions. |

Use **Account Setup** inside EC Settings to create or pick the ledger
accounts, or choose existing accounts approved by your accountant. Reuse
existing accounts where suitable; setup never posts a voucher.

## 3. Create the Shopify custom app (Dev Dashboard)

Since 1 January 2026, new custom apps are created in the Shopify
**Dev Dashboard**, not in store admin, and there is no static Admin API
token to copy. The app gives you a **Client ID** and **Client secret**;
Ecommerce Management exchanges them for a short-lived access token
(about 24 hours) and refreshes it automatically.

1. Go to [dev.shopify.com](https://dev.shopify.com) and sign in with the
   account that owns the store.
2. Choose **Apps → Create app → Start from Dev Dashboard**.
3. Name the app, for example `ERPNext Ecommerce`, and create it.
4. Open **Versions** and create a version:
   - Keep the default **App URL** (the app has no Shopify-side screen;
     opening it in Shopify admin shows a placeholder page — that is normal).
   - In **Scopes**, add:
     `read_orders,read_all_orders,read_customers,read_products,write_products`
     (`read_orders` alone covers only the last 60 days;
     `read_all_orders` is needed for older orders. `write_products` is
     required only to write SKUs back to Shopify and push ERP items to
     Shopify; the read-only order flow works without it, but product sync
     is incomplete without it — add it now to avoid a second release.)
   - Choose **Release**.
5. Choose **Install app**, select your store, and approve the permissions.
   Releasing a new version later does **not** grant new scopes to an
   existing install — install/approve again after every scope change.
6. **Protected customer data (required for orders).** Orders contain the
   buyer's name, phone and address, so Shopify blocks them until the app is
   approved for protected customer data:
   - In the app, open **Settings → Access requests**.
   - Next to **Protected customer data**, choose **Manage** or
     **Request access**.
   - Select **Customer data** and tick **Name**, **Email**, **Phone** and
     **Address**.
   - Give a reason such as *Order fulfilment and COD delivery for our own
     store*, then save/request. For a custom app this is normally granted
     right away, without review.
   - Without this step the orders dialog fails with HTTP 403:
     *"This app is not approved to access REST endpoints with protected
     customer data."*
7. Copy the **Client ID** and **Client secret** from the app's
   credentials/settings. Treat the secret like a password: put it only into
   EC Settings (next section), never into chat, email or screenshots.

Legacy note: a custom app created in store admin before 1 January 2026
keeps working with its static `shpat_` token. In that case leave Client
ID/secret empty in EC Settings and put the token in
*Shopify Access Token (Legacy)* instead.

## 4. Configure EC Settings

Open **EC Settings** in ERPNext and fill in:

**Company and accounts**

- Company, Default Courier (PostEx), Customer (the Shopify customer),
  Receipt Account, Income WH Account, Sales WH Account, Booking Account,
  Cost Center.
- **Enable Status Sync** and **Enable COD Payment Posting**: leave both
  **off** until testing is complete.

**Shopify section**

- **Shopify Store URL**: your `*.myshopify.com` address (not the custom
  domain). Find it in Shopify admin under Settings → Store details.
- **Shopify Client ID** and **Shopify Client Secret**: from step 3.
- **Shopify Access Token (Legacy)**: leave empty for Dev Dashboard apps.
- **Shopify API Version**: `2025-01` unless you have a reason to change it.
- **Shipping Item** and optional **Fallback Item**: from section 2.
- **Default Item Group**: group for ERP Items created by product sync
  (section 5). Leave empty to use the `Products` group if it exists.
- **Create Sales Invoice on Dispatch**: on (default) creates and submits
  the invoice at dispatch; off creates a draft invoice that must be
  submitted before settlement.
- **Cash Rounding Tolerance (PKR)**: default `5`. Cash differences within
  this post to the **Rounding Account**; larger differences block posting.
- **Rounding Account** and **Dispatch Warehouse**: from section 2.

Save. Also open **EC Courier → PostEx** and confirm the withholding
percentages and any courier-specific accounts. **Percentages are set per
courier** on the EC Courier form — **Withholding Income Tax Rate (%)**
and **Withholding Sales Tax Rate (%)** — because couriers can differ.
PostEx is seeded at 2% + 2%; verify against your own payout vouchers and
change them if your voucher shows different percentages. For any other
courier, open its EC Courier record and set its own percentages (0% is
allowed if a courier withholds nothing). With **Calculate Withholding
From Percentages** on, new settlements and payout drafts for that courier
calculate withholding from these percentages; with it off, withholding
amounts are entered manually on each settlement. Either way the
percentages copied onto a settlement can be edited there before
submitting if one voucher differs.

## 5. Product sync by SKU (do this before importing orders)

**Mapping principle: the SKU is the shared identity.** A Shopify variant
SKU equals the ERP Item code. Product names sync in whichever direction
you run; identity never depends on the title, so renaming a product on
either side never breaks the mapping.

**Price rule: prices never sync in either direction.** Online (Shopify)
prices differ from retail market prices, so:

- A Shopify price appears **only on the imported Sales Order/invoice
  lines** (so the COD total is right). It is never saved to the Item
  master or any price list.
- The ERP retail price (Standard Rate) is never pushed to Shopify, and an
  existing Shopify variant price is never overwritten.
- Product sync therefore moves **SKU and name only**. The Shopify price in
  the dialog is shown for information only, and a price difference is
  never flagged as a sync difference.
- New Shopify products created from ERP are **drafts with variant price
  0.00** — set the online price in Shopify admin before publishing. Each ERP Item also stores
its Shopify product/variant IDs (read-only custom fields written by sync),
which lets older orders import even if they still carry an empty SKU from
before sync wrote one back.

Open the **Item** list and choose **Shopify Products**. The dialog is a
preview: nothing changes until you tick rows and run an action, only
selected rows change, and nothing is ever deleted on either side. Use the
filter tabs at the top — **All**, **Need action**, **Mapped**,
**Bundles**, **ERP only** (stock items with no Shopify mapping, with
**Push selected to Shopify (draft)**) — each tab shows its row count, and
the one-line summary plus **How it works** explains the rules without a
wall of text. Actions are grouped: **Create in ERP** / **Link to ERP
item** first, then **Update ERP name**, **Push name/SKU to Shopify**,
**Bundle recipe** and **Unlink**. Each Shopify variant is classified:

| Status | Meaning | Action |
| --- | --- | --- |
| Mapped | SKU matches an ERP Item code, or the variant ID is linked to an ERP Item (the note says which). Name differences are flagged (price differences are expected and ignored). | Optionally update the ERP name from Shopify, push ERP name/SKU to Shopify, or **Unlink** to clear a stored variant link. |
| Bundle mapped | An enabled **EC Product Bundle** recipe exists for this Shopify combo SKU (or variant ID); the recipe components are shown instead of an ERP Item. | Nothing to create. Tick the row and choose **Bundle recipe** to view/edit the recipe. Create/update/push/link actions refuse bundle rows. |
| Missing in ERP | SKU exists in Shopify, no ERP Item with that code. | Tick and **Create in ERP** — or, if the product already exists in ERP under a different code, search for that Item by code or name in the row, click it, and **Link to ERP item** (see below). |
| Empty SKU | The Shopify variant has no SKU, so orders for it cannot import by SKU. A suggested SKU (from the title) is prefilled and editable. | Confirm/edit the SKU, tick, **Create in ERP**. The SKU is written back to Shopify first, then the ERP Item is created with that code. If the item already exists in ERP, search for it by code or name in the row, click it, and **Link to ERP item** instead — nothing is created. For a **combo**, instead tick the row and choose **Bundle recipe**: the recipe is set on that SKU (section 6) and no combo Item is created; afterwards **Create in ERP** on the bundle row only writes the confirmed SKU back to Shopify and the recipe. |
| Duplicate SKU | The same SKU is on more than one Shopify variant. | Fix the SKUs in Shopify admin, then Refresh. Sync will not guess. |
| Conflict | Variant is linked to one Item but its SKU matches another. | Tick and **Unlink** to clear the stored link, or fix the SKU in Shopify; sync will not guess. |

### Items already exist on both sides: link them, do not create

Often the product is already in ERPNext **and** on Shopify, but the ERP
Item code is a descriptive name (with spaces) while the Shopify SKU is
different or empty. Creating another Item would duplicate stock, so link
the two existing records instead:

1. In the **Shopify Products** dialog, find the Shopify row (Missing in
   ERP or Empty SKU).
2. In the **ERP Item** column of that row, click **Search existing ERP
   item by name or code…** and type part of the existing item's code or name. Matching
   active items appear in a dropdown as you type (clicking the box with
   nothing typed shows the most recently modified items; non-stock
   items are included and tagged). Click the item — its code fills in
   and the row is ticked for you.
3. Choose **Link to ERP item**, then confirm.

Linking stores the Shopify product/variant IDs on the existing Item.
Nothing is created or deleted, and name, price and stock are untouched.
From then on the row shows **Mapped**, and order import uses the linked
Item even if its code differs from the Shopify SKU or the SKU is empty
(import matches bundle recipe → SKU = Item code → linked variant ID).

**Optional SKU write-back.** Tick **Also write SKU to Shopify** before
linking if you also want the SKU in the row written to the Shopify
variant. Prefer SKU = Item code as the shared identity when you can:
it keeps Shopify, packing slips and ERP readable as one code. But a
descriptive Item code with spaces cannot be a SKU — enter a proper SKU
(letters, digits, dash, underscore, dot) in the row, or link without
writing; the variant link alone is enough for import. The ERP link is
saved first, so if the Shopify write fails (for example the
`write_products` scope is missing) the result says so per row and the
link still works; fix the scope and link again with SKU writing to
retry. A SKU that is another Item's code, or already used by another
Shopify variant, is rejected with an explanation.

**Conflicts are never resolved silently.** If the variant is already
linked to a different Item, or the Item you picked is already linked to
a different variant, linking stops and names the existing link. Tick
the mapped/conflict row and choose **Unlink** to clear a stored
link first (this deletes nothing and does not change the Shopify SKU,
so a row mapping by SKU = Item code keeps mapping by SKU), then link
again.

On the **ERP only** tab, stock items with no mapping are listed. Tick
and **Push selected to Shopify (draft)** to create
them in Shopify as draft products (variant SKU = Item code, price 0.00);
set the online price and activate them in Shopify admin when ready — the
ERP retail price is not pushed. Pushing an already-mapped item updates
its Shopify variant SKU and, for single-variant products, the title; the
Shopify price is never overwritten. If an unlinked Item's SKU already
exists in Shopify, push adopts and links that variant instead of creating
a duplicate.

Rules and limits:

- **Writing to Shopify needs the `write_products` scope** (SKU write-back
  and pushing ERP items). If you add it later: add the scope in the Dev
  Dashboard, **Release** a new app version, then **Install app** again and
  re-approve the permissions on the store. Until then, write actions fail
  with HTTP 403 and no ERP item is created for an empty-SKU row, so fixing
  the scope and retrying is clean.
- Creating ERP items needs a **Default Item Group** in EC Settings (or an
  existing `Products` group). Created items are stock items with **no
  Standard Rate taken from Shopify** — set the retail price in ERP
  yourself. Existing items are linked, never overwritten; use
  **Update ERP name** explicitly if you want the Shopify
  name to win (it changes the name only, never the price).
- Name conflicts are never auto-resolved: the preview flags the
  difference and you choose the direction per selected row. Prices are
  not compared at all.
- **Inventory quantities are not synced yet.** Shopify inventory is shown
  for reference only; ERP stock moves through Delivery Notes and returns.
- The dialog loads up to 1,000 Shopify products (250 per page) and shows
  at most 500 variant rows; run sync in batches for larger catalogues.
- After sync, order import maps each line by bundle recipe on the
  Shopify SKU → bundle recipe on the variant ID → SKU = Item code →
  linked Shopify variant ID → optional fallback item, and only then
  stops with a clear error.

## 6. Gift bundles (free items with a combo)

Shopify combos often include free gifts — for example a facial scrub with
a free bleach cream and hair-removal sachets, sold as one Shopify line.
An **EC Product Bundle** recipe expands that line on order import. The
recipe is set on the **Shopify combo SKU itself, inside ERPNext** — you
do **not** create an ERP Item for the combo, so combo items never pile
up in the Item list as offers change. Only the real main and gift items
exist in ERP, and only their stock moves.

- The single **main** component carries the **full Shopify line price**.
- Every **gift** component imports at **price 0**, with description
  *Free gift with …*, so the Sales Order / invoice / COD total still
  equals the Shopify total exactly.
- Quantities are recipe qty × ordered qty, and the Delivery Note deducts
  stock for the main item **and** every gift.

Set up a recipe:

1. Give the combo a SKU in Shopify. If it has none, open **Item list →
   Shopify Products**, tick the combo row and choose **Bundle recipe
   for selected** — the recipe form opens prefilled with a suggested
   SKU, the Shopify variant ID and the product title. (The variant ID
   lets orders match the recipe even before the SKU is written back;
   afterwards, **Create in ERP** on the bundle row writes the
   confirmed SKU back to Shopify and onto the recipe — it still creates
   no combo Item.)
2. Make sure every **component** (main + gifts) exists as a stock ERP
   Item (product sync, section 5, creates real items by SKU). The combo
   itself needs no Item.
3. Open **Product Bundles** in the Ecommerce Management workspace and
   create a recipe: **Shopify Combo SKU** = the combo's Shopify SKU,
   optional **Bundle Title** and **Shopify Variant ID**, then add
   components. Example for *Scrub + FREE bleach + sachets*: main = Scrub
   × 1 (Free Gift unticked), gifts = Bleach Cream × 1 and Hair Removal
   Sachet × 2 (Free Gift ticked).
4. Save. Validation requires exactly one main component, quantities
   above zero, no duplicate components, the combo SKU itself cannot be
   a component, and no nested bundles (a component cannot be another
   combo SKU with its own recipe — list its parts directly). One recipe
   per Shopify SKU. Untick **Enabled** to stop expansion without
   deleting the recipe.

In the **Shopify Products** dialog a combo with a recipe shows
**Bundle mapped** with its components, even though
no ERP Item exists for it. Create/update/push actions refuse bundle
rows with a clear message, so a combo Item is never created by sync.

Notes:

- Import matching order per line: bundle recipe by Shopify SKU, then by
  Shopify variant ID (covers empty/changed SKUs on older orders), then
  the normal SKU → Item mapping. The price rule is unchanged: the
  Shopify online price appears only on the imported order/invoice main
  line and is never saved to any Item.
- Dispatch needs no extra step: the Delivery Note and invoice carry the
  expanded lines, gift lines at zero, and the invoice total (main +
  shipping) is the COD amount.
- Returns: gift lines return at zero value with the main item; check the
  physical parcel contents against the component lines.
- If a combo imports as one line, check the recipe is **Enabled** and
  its **Shopify Combo SKU** exactly matches the SKU on the Shopify order
  line (or set the **Shopify Variant ID** on the recipe).
- Legacy: recipes created before SKU keying pointed at an ERP combo
  Item (**Legacy Combo Item** field). They keep working — on save the
  Shopify Combo SKU defaults to that item code — and the combo Item can
  be disabled/deleted once the SKU is set on the recipe and no open
  orders reference it. New recipes should leave the legacy field empty.


## 7. Daily flow

### 7.1 Import confirmed Shopify orders

1. Open the **Sales Order** list and choose **Shopify Orders**.
2. The dialog lists open, unfulfilled orders, newest first, with buyer,
   phone, city, items and total. Already-imported orders are badged and
   cannot be imported again.
3. Confirm the order with the buyer on WhatsApp first. Only then tick the
   order and choose **Import selected as Sales Orders**.
4. Each order becomes a submitted Sales Order against the Shopify
   customer, with buyer name, phone, address and Shopify order ID/name on
   custom fields. Amounts are re-fetched from Shopify at import; the
   Shopify price goes on the Sales Order lines only and is never saved
   to the Item master or a price list. If the
   ERP total differs from the Shopify total by more than PKR 1, the import
   is rejected so tax/discount setup mistakes surface early.
5. **Old orders before the cutover.** Set **Shopify Cutover Date** in
   EC Settings (the day the new process starts). If it is empty, the
   latest Historical Clearance cutover date is used instead; with no
   date anywhere, nothing is marked. Orders created before the cutover
   still open in Shopify are badged **Old — before cutover**, muted, and
   counted under the **Old** tab (All / New / Old / Imported). They may
   already be delivered and cleared under the old manual process, so
   clean them up in Shopify — fulfil or archive them there — instead of
   importing. Importing an old order is never silent: selecting one
   shows a warning in the dialog and needs a second explicit click
   (**Click again to import OLD orders**), and the server rejects old
   orders without that confirmation.

### 7.2 Dispatch

1. Open the submitted Sales Order and choose **Dispatch Order**.
2. Enter the courier, the **PostEx slip/CN number**, dispatch date,
   booking charges, COD amount and terms (default **Credit** — PostEx
   takes parcels on credit and cuts the charges from a later payout).
3. One transaction creates and submits the **Delivery Note** (stock out),
   creates the **Sales Invoice**, and records the **EC Shipment** linked
   to Sales Order, Delivery Note and invoice. The CN is visible on all
   three. Duplicate dispatch and duplicate CN are rejected.

The older manual flow still works: submit a Sales Invoice yourself and use
**Book Shipment** on it.

**Cancelling a dispatched (or test) order.** Cancel in this order:
**Sales Invoice → Delivery Note → Sales Order**. Cancelling any of the
three automatically deletes the linked EC Shipment (it is not submittable,
so it cannot be cancelled itself) and clears the CN from the Sales Order
and invoice; the cancelled documents can then be deleted, and the order
can be dispatched again with a fresh CN. Alternatively, open the
**EC Shipment** and choose **Cancel / Delete Shipment** first (Accounts
Manager / System Manager only — the button needs the DocType delete
permission, so run `bench migrate` after updating for the permission to
take effect), then cancel invoice, delivery note and order. A shipment
that is settled (referenced by an EC Settlement collection/cutting line),
delivered/return-submitted, physically returned, archived, or tied to a
booking Journal Entry **cannot** be deleted: the cancellation stops with
a message naming the shipment — reverse/cancel the EC Settlement first.
Already stuck with a cancelled order whose invoice/delivery note will not
delete? Update, migrate, restart, then either delete the EC Shipment with
the button above or cancel the remaining documents; the shipment is
removed automatically and the links are released.

### 7.3 PostEx booking file

1. When PostEx sends the booking-detail Excel file, save it as an
   **EC Booking Review** (private file; never commit statements or customer
   data to git).
2. Choose **Apply Statuses to Shipments** to write Delivered / Return
   Submitted / Moved to Origin Branch / UnDelivered statuses onto matched
   shipments by full CN. Settled and physically returned parcels are never
   overwritten, and COD mismatches are listed as exceptions.
3. Choose **Create Payout Draft** to draft an EC Settlement prefilled with
   delivered, unsettled, positive-COD collections. Unmatched or mismatched
   rows are listed as exceptions instead of being included silently.

### 7.4 Weekly COD payout voucher

PostEx pays roughly weekly against a **COD Cash Payment Voucher**: a list
of delivered CNs with gross COD, less WH Income Tax and WH Sales Tax
(2% + 2% on the sample voucher), and then a handwritten lump-sum deduction
for previous parcels' delivery charges — including return parcels, whose
charges still have to be paid. Cash is paid at the counter.

On the draft EC Settlement:

1. Enter the voucher **Payment ID**, payout date, the handwritten
   **lump cutting** total, and the **cash actually received**.
2. Withholding is calculated from the percentages on the draft, copied
   from the courier's EC Courier record (PostEx defaults to 2% + 2%;
   other couriers use whatever percentages you set for them). Verify
   both amounts against the voucher, and edit the percentages on the
   settlement itself if this voucher differs. If **Calculate
   Withholding From Percentages** is off for the courier, enter the
   withholding amounts manually instead.
3. The lump cutting is allocated oldest-first across unpaid credit
   booking charges of the same courier — including return, zero-COD and
   previous parcels not in this payout — generating individual cutting
   lines. It cannot exceed total open charges and cannot be combined with
   manual cutting lines.
4. Save and check the expected net against the cash received. A difference
   within the rounding tolerance posts explicitly to the rounding account;
   a larger difference blocks posting until it is explained.
5. Submit only when **Enable COD Payment Posting** is on and the figures
   are verified. Submission allocates gross COD to the invoices and debits
   net cash plus deductions in one Payment Entry. Cancel through the
   EC Settlement to reverse the linked receipt.

Worked example (real voucher shape): gross PKR 17,992, withholding
359.84 + 359.84, lump cutting 3,800, expected 13,472.32, cash received
13,470 — posts with PKR 2.32 rounding.

### 7.5 Returns

A courier return status alone does not restore stock. Inspect the physical
parcel, record condition notes and receipt on the EC Shipment, then use
**Draft Sales Return** and check quantities, warehouse and any previous
credit before submitting. Return-parcel delivery charges remain payable
and are cut from a later payout like other credit charges.

### 7.6 Dashboard

Opening **Ecommerce Management** lands directly on the **Dashboard**
(also at `/desk/ecommerce-management/ec-dashboard`; note the short
`/desk/ec-dashboard` link alone renders the workspace in Frappe v16,
so always use the full module-prefixed link) — the workspace route
redirects there for
dashboard roles, so there is no shortcut grid to click through first.
Every workspace shortcut is also a quick action on the dashboard, and
the layout is fluid full-width (capped and centred only on very wide
screens). It is the daily money picture, scoped to
the EC Settings company/customer, with historical parcels excluded:

- **COD still to receive** — delivered parcels not yet on a submitted
  settlement, with count. When Historical Clearance has been run, the
  headline figure includes its opening balance (past delivered COD not
  yet paid) and the card says so — *from historical clearance* when no
  live parcels exist yet, *incl. historical opening balance* once they
  do — so a freshly cleared store does not show a misleading zero.
- **COD collected this month** — gross on submitted settlements posted
  this month, plus how many settlements are still draft.
- **Delivery charges open** — unpaid credit-terms charges (fees minus
  cutting already deducted), including the return-charges part and,
  labelled the same way, the historical-clearance opening charges.
  Re-run Historical Clearance once the opening parcels settle so the
  opening part drops away instead of double counting.
- **Pending dispatch** — imported Shopify orders with no shipment yet,
  plus orders imported today / this week.
- Last 8 weeks delivered vs returns bars with gross COD collected per
  week, parcels by status, open balances (returns, historical-clearance
  opening balances and cutover date when saved, latest booking-review
  exceptions including missing invoices), recent shipments and recent
  settlements, and quick actions to Orders, Products, Booking Reviews,
  Settlements, COD Overview and Settings. KPI cards are clickable.
- A fresh install shows zeros plus setup hints (Shopify not connected,
  COD posting off) instead of errors.

To land on it at login, set your user home page / default workspace to
Ecommerce Management — the dashboard opens by itself — or bookmark
`/desk/ecommerce-management/ec-dashboard`.

## 8. Cleaning up past parcels (historical clearance and cutover)

Use this once, when past parcels were handled manually — some ERP
entries missing, some orders entered as walk-in or under another name —
and the payout slips are the only proof of what the courier has already
paid. The goal is a short, explicit open list and a clean start, not
recreating history.

1. Gather every payout slip / COD cash payment voucher you still have
   for the period covered by the booking file.
2. Open the **EC Booking Review** for that file and choose
   **Historical Clearance**.
3. Set the **cutover date**: parcels booked after it belong to the new
   process. Paste the CNs from the slips, one full CN per line (commas
   and spaces also work), and choose **Run clearance**.
4. Every parcel in the file is classified:
   - **Delivered and cleared on a slip** — COD received; its delivery
     charges also count as cleared.
   - **Delivered, COD not yet cleared** — money still to receive.
   - **Delivered with zero COD** — nothing to collect; charges may
     still be open unless the CN is on a slip.
   - **Return, charges cleared / still open** — return charges are
     payable and are normally cut from a later payout.
   - **In transit or other status** — not final yet.
   The dialog shows counts, COD cleared/open, delivery charges
   total/cleared/open, return charges open, a withholding estimate on
   cleared COD (information only), the open CN lists, and any slip CNs
   that are not in this file. The summary, cutover date and pasted CNs
   are saved on the review; re-running updates them.
5. **Download CSV** for a CN-level record (no buyer names or phone
   numbers) to verify against the slips with your accountant.
6. **Archive cleared parcels** writes locked historical shipment
   records only for cleared delivered parcels whose matched invoice
   (under the configured Shopify customer) is already fully paid and
   equals the COD. Parcels without an invoice, with an open invoice,
   or entered under another customer are reported and left untouched —
   they stay in the clearance result and CSV only. Archiving has no
   accounting, stock or settlement effect, historical shipments are
   excluded from settlement and cutting, and it is safe to re-run.
7. Treat the open lists as opening balances to verify manually:
   delivered-not-cleared COD is receivable from the courier, open
   delivery and return charges are payable to the courier. Agree them
   with the next payout voucher before posting anything for the past.
8. From the cutover date, every Shopify order goes through the new
   flow only: Shopify Orders dialog, WhatsApp confirmation, import as
   Sales Order, Dispatch Order with the slip CN. Do not enter Shopify
   orders as walk-in or under another name any more, and do not
   recreate missing past entries — the clearance CSV is their record.

## 9. Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `Password not found for EC Settings ... shopify_access_token` | Fixed in current code: an empty legacy token field is treated as missing. Update the branch and restart. |
| HTTP 403 *"not approved to access REST endpoints with protected customer data"* | Complete step 3.6 (protected customer data: Name, Email, Phone, Address). |
| HTTP 403 *"requires merchant approval for read_orders scope"* | The scope is missing from the released version or the store has not approved it. Add scopes, release a new version, then install/approve again on the store. |
| Shopify rejected the app credentials (HTTP 401/403 on token exchange) | Wrong Client ID/secret, wrong store URL (use the `*.myshopify.com` host), or the app is not installed on that store. The app and store must be in the same Shopify organization for the client-credentials grant. |
| Import stops naming a SKU / `(empty SKU)` | Run **Shopify Products** sync from the Item list (section 5): create the ERP Item, link an existing ERP Item to the variant if the product already exists on both sides, confirm a SKU for empty-SKU variants so it is written back to Shopify, set a bundle recipe on the SKU for combos (section 6), or set a fallback item in EC Settings. Older orders with an empty SKU still import once the variant is linked or a recipe carries its variant ID. |
| Product sync: Duplicate SKU / Conflict | The same SKU is on multiple Shopify variants, or a variant is linked to a different Item than its SKU matches. Fix SKUs in Shopify, or tick the conflict row and **Unlink** to clear the stored link; sync never guesses identity. |
| Shopify Products dialog looks old, messy, or the item search field is missing | Stale cached JavaScript after an update. On the bench run `git pull`, then `bench --site <site> clear-cache` and `bench restart`; in the browser do a hard refresh (**Ctrl+Shift+R**) and reopen the dialog. The current dialog has filter tabs (All / Need action / Mapped / Bundles / ERP only) and a blue-outlined **Search existing ERP item by name or code…** box in every Missing/Empty-SKU row. |
| Item search in a sync row shows "No items found" | The search matches active ERP Items by code or name as you type. Check the spelling, and check the Item is not **disabled** in ERP — disabled items and the EC Settings shipping/fallback items never appear. Clearing the box shows the most recently modified items. |
| Link refused: already linked to another Item/variant | Links are never stolen silently. The message names the existing link: **Unlink** on that mapped row first, then link again. |
| Link saved but SKU write failed | The ERP link works by variant ID already; only the optional Shopify SKU write failed, usually a missing `write_products` scope. Add the scope, release, re-approve on the store, then link again with **Also write SKU to Shopify** ticked. A SKU with spaces is rejected before saving — enter a proper SKU in the row or link without writing. |
| HTTP 403 on SKU write-back or pushing items | The app lacks `write_products`, or the store has not approved it. Add the scope in the Dev Dashboard, release a new version, install/approve again on the store, then retry. |
| Import rejected: total differs by more than PKR 1 | Check ERP tax templates, discounts and shipping item setup against the Shopify order total. |
| Old orders keep showing in the Shopify Orders dialog | They are still open/unfulfilled in Shopify; Historical Clearance only closes ERP records. Set **Shopify Cutover Date** in EC Settings so they are badged **Old — before cutover**, then fulfil/archive them in Shopify. Importing one needs the explicit second click and is rejected server-side without it. |
| Orders dialog is empty | Only open, unfulfilled orders are listed, newest first, capped at 50. Fulfilled/cancelled orders do not appear. Without `read_all_orders`, orders older than 60 days are invisible. |
| Combo imports as one line, gifts missing | Create/enable an **EC Product Bundle** recipe on the Shopify combo SKU (section 6) — no ERP combo Item is needed — with exactly one main component and gifts ticked. Check the recipe SKU matches the order line SKU, or set its Shopify Variant ID. |
| Bundle will not save: exactly one main | Tick **Free Gift** on every component except the main product, which carries the full line price. |
| Cancelled order: invoice/delivery note will not delete, EC Shipment has no Delete button | The EC Shipment linked to them blocks deletion, and older versions gave no role delete permission on EC Shipment. Update the branch, run `bench --site <site> migrate` (applies the Accounts Manager / System Manager delete permission), clear cache and restart, hard-refresh the browser, then cancel Sales Invoice → Delivery Note → Sales Order (the unsettled shipment deletes itself), or open the EC Shipment and use **Cancel / Delete Shipment**. Settled/delivered shipments refuse with a message naming them — cancel the EC Settlement first. |
| Historical Clearance: slip CNs not in this file | Those CNs were paid on a slip but are not in the uploaded booking file — usually a different period. Upload the booking file covering those dates, or keep them on the slip list for the next file. |
| Historical Clearance: parcel skipped when archiving | Only cleared delivered parcels with a matched, fully paid invoice under the configured Shopify customer are archived. Missing, open, amount-mismatched or other-customer invoices are reported per parcel and left untouched; they remain in the clearance result and CSV. |
| Historical Clearance button or fields missing | Update the branch, run `bench --site <site> migrate` (adds the clearance fields), clear cache, restart, then hard-refresh the browser (**Ctrl+Shift+R**). |
| Historical Clearance buttons seem to do nothing | Hard-refresh (**Ctrl+Shift+R**) after updating so the new dialog script loads. **Archive cleared parcels** now asks for confirmation inside the dialog — click it once, read the message under the buttons, then click **Click again to confirm archive**. Every button shows its progress and result or error message inside the dialog; if CSV does not download, allow downloads for the site and retry. |
| Lump cutting exceeds open charges | The handwritten deduction is larger than unpaid credit charges recorded in ERP. Check for shipments booked outside the app or fees recorded with different terms. |
| Settlement will not post: difference | Cash received differs from expected by more than the rounding tolerance, or no rounding account is configured. Verify Payment ID, CN list, withholding and lump cutting against the voucher. |
| Dashboard blank, missing, or shortcut not shown | Update the branch, then `bench --site <site> migrate` (syncs the `ec-dashboard` page and workspace), `bench build --app ecommerce_management`, `bench --site <site> clear-cache`, `bench restart`, and hard-refresh (**Ctrl+Shift+R**). Check with `verify_install` — it now also requires the Page. |
| Dashboard loads but looks unstyled (KPI text in plain strips, chart weeks stacked) | The desk is serving a stale CSS asset bundle from before the dashboard styles existed. The page now also injects its own styles, so updating the branch, `bench build --app ecommerce_management`, clear-cache, restart and hard-refresh (**Ctrl+Shift+R**) fixes it; if it persists, check the browser network tab for a 404 on `/assets/ecommerce_management/css/ecommerce_management.css`. |
| Opening Ecommerce Management shows shortcuts first and the dashboard only after refresh, or dashboard is narrow with empty space on the right | Update the branch, `bench build --app ecommerce_management`, clear cache, restart, hard-refresh (**Ctrl+Shift+R**), then open the app again. The landing script checks the URL itself on first load (not only route changes) and hard-navigates to the dashboard, so no refresh should be needed; the dashboard is fluid full-width. A stale JS asset bundle keeps the old behaviour. |
| Dashboard exceptions look like every parcel (e.g. 83 / 83) | Older builds counted every parcel without a shipment as a missing invoice. Current builds count only unmatched parcels and real differences, and drop CNs that have since gained a shipment (including the historical archive). Update, clear cache, restart, hard-refresh. |
| Dialogs white/unreadable in dark theme (summary box, table header) | The desk theme leaves some background variables light while text turns light. Dialog styles are injected by JS (`ec_styles.js`) with explicit dark surfaces and JS dark-mode detection, so they no longer depend on the CSS asset bundle being fresh. Update, `bench build --app ecommerce_management`, clear cache, restart, hard-refresh (**Ctrl+Shift+R**). If a bookmark opens the shortcut grid, it is the short `/desk/ec-dashboard` link — use `/desk/ecommerce-management/ec-dashboard`. |
| `git fetch origin` fails on the bench | Your remote has another name (often `upstream`). Run `git remote -v` and use that name. |

## 10. Safety rules

- Keep customer statements, payout vouchers, credentials and site
  configurations out of version control. The repository `.gitignore`
  already excludes spreadsheets, PDFs, images and `.env` files — keep it
  that way.
- Never paste the Shopify Client secret or any token into chat or email.
  It belongs only in EC Settings (a Password field).
- Back up before every migrate on a production site, and test new
  branches on a disposable site with COD posting off first.
- Verify withholding rates, accounts and tax treatment with your
  accountant; the app records what the voucher says, it does not decide
  tax treatment.
