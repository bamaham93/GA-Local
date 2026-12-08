# Staff Email Proof of Concept

The staff-only Web Tools menu contains a read-only Gmail subject list and a simple
message composer. The subject list loads at most 30 recent inbox headers on
page refresh. It does not fetch message bodies or attachments and opens each
message through Gmail's `rfc822msgid:` search. Messages without a Message-ID link
to the inbox.

## Runtime settings

Configure these independently in development and production using the existing
deployment secret mechanism:

- `CROSSCUT_IMAP_HOST` (defaults to `imap.gmail.com`)
- `CROSSCUT_IMAP_PORT` (defaults to `993`)
- `CROSSCUT_IMAP_USERNAME` (full Google mailbox address)
- `CROSSCUT_IMAP_APP_PASSWORD` (Google app password for that mailbox)
- `CROSSCUT_IMAP_TIMEOUT_SECONDS` (defaults to `10`)

The IMAP mailbox should be the same Google mailbox used by the configured
CrossCut outgoing email account. The app password is read only from the
environment/deployment secret store. Do not put it in source control, a database
row, or a support message.

## Safe connection check

Sign in with a Django staff account and open **Web Tools > Received Email Subjects**.
That page performs the bounded read-only connection check and displays a safe
configuration or connection status. It never displays credentials or provider
exception details. A successful empty inbox is shown separately from a failed
connection. Refresh the page to retry; no background mailbox polling runs.

## Sending

Compose uses CrossCut's existing SMTP sender resolver and operational email
delivery service. Each message is sent only after **Send email** is submitted.
Recipients are fully validated before delivery. The rich-text body is sanitized
to a formatting allowlist, and the mail includes a plain-text alternative.
Automated tests use Django's in-memory email backend or a mocked sender and do
not deliver real email.
