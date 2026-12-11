# Set Tags / Set Invoices

Issue: https://github.com/bamaham93/GA-Local/issues/601

Open **Inventory → Set Tags / Set Invoices** (`/inventory/set-tags/`).
Any authenticated user can record a quantity sold. Staff manage item descriptions,
stock counts, optional SKU, separate EBMS PO/invoice numbers, website links and
notification settings. Collections are optional; they organize lists such as
Holiday Sale 2026 without introducing a promotion/category workflow.

## Recipients and sending

In Django Admin, add **Set Tag Email Recipients**, a separate email list like
Sold Shed Email Recipients. No addresses are copied from the shed list. Configure
the existing per-user SMTP credentials/global SMTP fallback as for shed emails.
Templates are `templates/emails/set_tag_sold.{txt,html}` and sends use the existing
`send_operational_email` helper and `OperationalEmailAttempt` audit log.
There is no generic editable template model or daily digest in the current code.

Choose **Every sale** or **Sold out only** on each item. The import uses sold-out
only for multi-unit items. No scheduler/digest is added. A partial sale reports
the remaining count; selling the final unit asks marketing to remove the listing.
Emails include both EBMS references and an optional public item link, falling
back to the collection's shared sheet/folder link. Application URLs are never
generated in these emails; known local/CrossCut links are excluded.

Sales and stock updates commit together. A submission UUID prevents duplicate
stock changes, and a conditional database update prevents negative stock.
SQLite writer contention retries the complete sale transaction with bounded
backoff; persistent contention returns a retryable form error instead of HTTP 500.
Item edits in both the regular UI and admin use an optimistic version check;
stale edits cannot restore stock sold while the edit form was open.
Notification snapshots retain the original remaining quantity and item details.
Email is attempted after the transaction commits; failures do not undo a sale.
Delivery state uses `NotificationDelivery` with `set_tag_sold:<sale ID>`.
SENT/SENDING deliveries cannot be retriggered by retries. FAILED deliveries can
be retried using the **Retry failed / pending sale emails** admin action on
Set Tag sales. An interrupted SENDING attempt needs investigation of the SMTP
audit before an administrator changes its state; automatic retries could duplicate
a message accepted by SMTP just before the interruption.

The optional ntfy mirror is disabled by default by
`FEATURE_FLAGS['ntfy_set_tag_sold_notifications']`. If enabled, production uses
`NTFY_SET_TAG_TOPIC` (default `crosscut_set_tags`), separately from shed messages.

## Test sending

Select an item in Django Admin and choose **Send TEST email**. No sale or stock
change is recorded. Only `CROSSCUT_SMTP_TEST_RECIPIENT` receives the email and
ntfy uses `NTFY_TEST_TOPIC`, never either production topic. The same test action
is available on sale history. Tests mock transport/use Django's memory backend;
running the test suite does not send real emails.

## Initial import

Export only the full **Marketing Sheet** tab to CSV. Do not also import the
filtered Holiday Sale Shoot List. From the repository root, use an absolute CSV
path (the root manage.py wrapper changes directory):

```powershell
python manage.py import_set_tags C:\path\marketing.csv --collection "Holiday Sale 2026" --source-link "https://docs.google.com/spreadsheets/d/1gPUYofNIRurq_r9zhDagUiYjpp1skIgcL2Fbd6aCqM0/edit#gid=1118580335" --dry-run
```

Review output, then omit `--dry-run`. Import creates records without sending
emails. Repeating the same CSV/collection skips existing source rows and never
restores stock already sold. Do not use the command to synchronize a reordered
or changed spreadsheet. The command is atomic; an invalid row aborts the import.

- Invoice-number one-offs populate the EBMS invoice field, leaving SKU blank.
- Discounts such as `60% Off Retail` become numeric percentages.
- The Previously Sold rocker becomes confirmed zero stock.
- Blank counts become **Needs stock count**, requiring staff confirmation before
  sales. They are not reported as sold out.
- Free-text locations are retained. Category and photography flags are ignored;
  the sheet remains the photography tracker.
- Optional additional CSV headers: `EBMS PO`, `EBMS Invoice`, `Website link`.

Apply migration `0087_set_tag_tracking` and verify on dev before production.
The migration adds only these models/constraints and notification choices; no
existing business records are replaced.
