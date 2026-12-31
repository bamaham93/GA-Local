# Clipboard Lookup

Copy an identifier from any program, press **Clipboard Lookup** in the navbar, and
CrossCut shows the matching record with text ready to paste into a PO memo, an
invoice or a delivery task. It only reads. Nothing in CrossCut or EBMS changes.

## What it recognizes

| Identifier | Found in |
| --- | --- |
| Shed or shade structure serial | Sheds, shade structures |
| Customer ID | Sheds, shade structures, extra load items |
| PO number | Extra load items, POs linked to sheds, Set Tags |
| Extra load item serial | Extra load items |
| EBMS invoice number, Set Tag item number | Set Tags |
| Truck load: `2027-3`, `2027 Load #3`, `Load 3` | Truck loads |

- Matches are exact, ignoring case and extra spaces. Punctuation and leading zeros
  count, except in load numbers.
- If more than one record matches, choose one from the list. A PO that is on both a
  Set Tag and a load item lists both. `Load 3` without a year lists every year.
- A stock code such as `GAGA` matches many sheds. The first 50 are listed, open
  work first.

## What the dates mean

| Shown as | Meaning |
| --- | --- |
| Received | The date the load, or the extra item itself, was marked received |
| Est. Arrival | The Load Planning Dashboard's estimate: the week after pickup |
| Truck Received, Item Not Marked Received | The truck is closed but this item is still pending |
| Received (date not recorded) | The item is in stock or sold but its load is not marked received |
| Arrival Date Unknown | No load, no pickup date, or a pickup older than the dashboard shows |

Something riding inside a shed uses that shed's load. A shed shipped in parts lists
each part's load. An estimate is never a customer delivery appointment.

## Clipboard access: HTTPS and HTTP

- **HTTPS or localhost:** the button reads the clipboard, after the browser asks once.
  Text that is not shaped like one identifier is not sent.
- **Plain HTTP, permission refused, or an older browser:** the same panel opens with
  the field ready. Paste with Ctrl+V (Cmd+V on Mac) and press Enter. Copy still works,
  and the text can always be selected and copied by hand.

See [`https.md`](https.md) for turning on HTTPS. This feature does not need it.

The clipboard is read only when the button is pressed. It is changed only when
**Copy** is pressed. Copied text is sent by POST, so it is not in access logs, and it
is removed from Sentry error reports.

## Limits

- Results follow the logistics map's store rules: people limited to a store see that
  store's records and records with no store. Set Tags have no store, so everyone
  signed in can find them.
- Customer names, historical inventory and SKUs on PO lines are not searched. Use the
  Search box for those.
- Invoice numbers are recorded only on Set Tags.
- The wiki, Django admin and 3D Shed Designer have their own layouts without the
  CrossCut navbar, so the button is not there.

Code: `delivery/services/clipboard_lookup.py`, `delivery/clipboard_views.py`,
`static/js/clipboard_lookup.js`.
