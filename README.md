# Ecommerce Management

ERPNext v16 development starter for manual Shopify orders and PostEx reconciliation.
Test on a disposable staging site before rollout. This build has no financial or stock posting.

## Development

Use Python with openpyxl installed. Run from the repository root.

    python -m unittest discover -s tests -v
    python -m ecommerce_management.review /private/path/bookings.xlsx

The CLI reads the first active sheet and prints aggregates only. Keep courier reports and secrets outside Git.
The preview function expects verified prior settlements and open credit balances, keyed by CN.
Allocate handwritten cutting separately from withholding amounts. Cash-paid bookings have no open credit.
A voucher can cover charges from other shipments. Differences require review.

## Staging

From a v16 bench with ERPNext, get this app from the Git remote, then run
`bench --site STAGING install-app ecommerce_management`. Installation adds six site-wide
Sales Invoice fields with list filters for order, buyer, phone and CN.
Set postex_company, postex_token and postex_tracking_path privately in site configuration.
Confirm the merchant GET path on api.postex.pk with PostEx, ending in /{cn}.
The button checks a submitted invoice on demand. It does not persist or change payment status.
Verify support for hyphenated CNs and the statusCode/dist response against the merchant account.

## Still to implement

- Persist shipment history, validate unique CNs and review unmatched Excel rows.
- Schedule status checks with retries after merchant validation.
- Store vouchers with unique payment IDs, lock allocations and check outstanding balances
  before creating native Payment Entries. Reverse allocations on cancellation.
- Require physical return inspection before creating credit notes and stock movements.
- Test Frappe migration, permissions and accounting on staging.
