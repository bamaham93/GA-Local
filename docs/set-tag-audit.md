# Marietta Website & photo audit

Staff enter from **Set Tags / Set Invoices → Website & photo audit**.
The page and PDF use the same saved snapshot reconciliation and sale-time filters.
Counts overlap when one row has multiple discrepancies. Current stock includes
unconfirmed counts for review; dated sales include partial events and depletion.
Legacy undated sold-outs appear only in All sold-out. Manual rows require location Marietta. Existing CSV source rows are included
through the Stock - Marietta import provenance, including Previously Sold rows.

Correct identities with **Confirm or correct links**, using the existing product
and photos URL fields. The marketing/collection URL is not product identity.
Mark sold opens the existing explicit quantity form with remaining stock, history
and delivery status. Existing admin Set Tag sales retry failed delivery. Audit
GETs and refresh never invoke that sale/notification service.

## Runtime setup and refresh

An administrator configures **Set tag photo roots** in Django Admin, optionally
scoped to collections. Roots must be actual Drive folder IDs, never URLs.
Overlapping/nested roots are scanned once per folder ID, retaining collection
scope. Changed roots invalidate the prior photo snapshot until refresh succeeds.

Run `python manage.py refresh_set_tag_audit` separately from web requests.
Snapshots persist in the database and become stale after 24 hours. Failures retain
last-known rows and last-success timestamps, mark the source incomplete, and
suppress absence findings. An empty/unrecognized website layout or unknown
product category is incomplete, not proof of empty stock. Sale is a subset.
The scanner refuses redirects. It reads the two fixed storefront pages and,
only during explicit refresh, corroborates explicitly SOLD simple furniture
cards against their canonical product detail URLs on the same trusted host.
At most 25 unique product details are read per refresh (10-second timeout each),
deduplicated across both pages; there are no retries. Missing, failed, redirected,
ambiguous or limit-skipped details leave the row in Needs review and suppress
sold-status disagreement findings. Standalone IN STOCK badges count as card
evidence. Parent badges never establish variant availability. Card and detail
text, URL, check time and read state remain separate evidence in the report/PDF.

Set `CROSSCUT_AUDIT_DRIVE_TOKEN_PROVIDER` to an operator-installed Python callable
in CrossCut's runtime. It returns `{"access_token": ..., "scopes": [...]}` using
CrossCut's own approved credentials; the exact granted scope must be
`https://www.googleapis.com/auth/drive.metadata.readonly`. The provider owns token
refresh. No credentials or interactive assistant Drive authorization are supplied
by this feature. The feature uses Drive v3 metadata GETs for configured roots and
their descendants, never file contents or sharing/ACL updates.

Explicit photo links match folder IDs regardless of names. Optional verified
folder `appProperties` are `crosscutVerifiedSetSKU` and
`crosscutVerifiedInvoice`; this scanner only reads those properties. It never
sets them. SKU strings preserve zeros and compound set boundaries. A known folder
that disappears from a complete scan is labeled missing **from scanned roots**;
a linked ID never observed under approved roots remains inaccessible/unverified.
A 404 can conceal permissions and is never proof of deletion. Unsupported hosts
are not fetched. Existing unlinked, empty, inaccessible and unverified folders
remain distinct. No automatic link writes occur.

## Website prices

Each refresh also reads the retail price (struck through) and sale price (red) from every furniture card and saves them on Set Tag items that the audit matched to exactly one listing with a confirmed identity: an explicit product link, a unique exact SKU or a verified invoice. Shared products, missing variants, listings claimed by two items and variable products (a price range or "from" price) get no price. A listing that shows no price leaves the saved prices alone. The Set Tags list shows Retail and Sale columns and can filter and sort by website price (the sale price when there is one, otherwise retail). Prices only change when the audit refreshes: the `refresh_set_tag_audit` command, or the "Refresh Set Tag audit" scheduled job, which can be scheduled nightly from the Django admin.

## Verification and release limits

Fixtures cover exact identifiers, Bristol Counter vs Dining, conflicting Bristol
Bar Chat SOLD cards versus separate SOLD/numeric-stock product detail evidence, and a Comfo-Back Single Glider requiring a
variant. Variable parent SKUs are excluded from identity. No title matching or
inferred stock from discounts/made-to-order text is used.

Live storefront reads from the Work computer returned HTTP 403 on 2026-12-14.
The conservative WooCommerce card adapter is tested against authored fixtures;
current live markup compatibility remains unverified. Drive runtime credentials
were not configured or exercised. This is not evidence of a live feed. The
operator must verify successful snapshots with the deployed app and approved
runtime scope before relying on absence buckets.

Migration 0091 depends on existing 0090 from #641/#642. Do not duplicate 0090 or
promote this code to main before #642. The required Windows dev deployment and
UI/PDF smoke check remain release gates; cloud unit tests do not replace them.
