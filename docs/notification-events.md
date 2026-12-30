# Notification events, rules and recipient lists

Issue #590, Phases 1 and 2. This describes what sends email today and how to add another message.

## The three parts

| Part | Where it lives | Who changes it |
| --- | --- | --- |
| **Event**: a business fact with an occurrence key | `<app>/notification_events.py` | Developer |
| **Template**: one message for one audience | Registered with its event | Developer (an editor is Phase 4) |
| **Rule**: event + template + recipients + on/off | Admin → Notifications → Notification rules | Administrator |

A rule sends to an **Always send to** list. It can also have an **Optional recipients** list, which staff choose from when they send a message by hand. Lists are under Admin → Notifications → Recipient lists. Clear **active** to pause an address. New rules start turned off.

## What raises an event

| Event | Raised by | Not raised by |
| --- | --- | --- |
| `shed_sold` | The Sold button (`sell_shed`); an admin's **Resend** | Receiving a pre-sold shed, editing status, imports |
| `load_ordered` | **Send email** on the load-ordered preview | Ordering a load, changing dates, opening the preview |
| `load_order` | **Order this load** on a released packet. Goes to the shed manufacturer. | Releasing a packet, **Mark Load Ordered** |

Load received still uses its own ntfy hook on `TruckLoad` and sends no email. Set Tag sales keep their own workflow and recipients.

## Duplicates, failures and resends

- The delivery row is a claim on (occurrence key, channel, rule). `Prepared` changes to `Sending` in one database update, so a double click makes at most one SMTP call. An existing row never permits another send.
- **Failed** means the server refused the message or was never reached.
- **Outcome unknown** means the connection dropped or timed out after sending began. The message may have arrived. CrossCut does not retry it.
- A row left at **Sending** means CrossCut stopped mid-send. Treat it as unknown.
- A deliberate resend uses a new occurrence key and appears as its own row.
- A failed email never undoes the sale.

The sender is the person who acted, then the global fallback user. If neither has a credential, the delivery fails with that message. Credentials are never stored with a delivery.

## Sold-shed change-over

Migration `notifications.0003` copies every address from the old **Sold Shed Email Recipients** table into the **Sold shed emails** list and creates the enabled rule that replaces the hard-coded path. Addresses that differ only by capital letters become one. The old admin page now forwards to the new list.

**Rollback:** the old table is untouched, so earlier code still finds its recipients. Addresses changed after the change-over must be re-entered there.

## Adding an event

1. Create `<app>/notification_events.py` and `register(EventDefinition(...))` with one template per audience.
2. Call `dispatch_event(Event(type, key, actor, data, audit))` from the service that knows the action happened. Do not use `post_save`.
3. Add the value to `NotificationDelivery.EventType`.
4. Create a rule in the admin when you are ready to send.

Tests cannot reach live services: `conftest.py` blocks outgoing `requests` calls, and Django uses its in-memory mailbox.

## Not built yet

The email builder (Phase 4) is in [`email-builder.md`](email-builder.md).

Load-received emails (Phase 3), a transactional outbox with a worker (5) and customer messages (6). Delivery is still synchronous.

## Load ordered email

Issue #651. On an ordered load, **Send Load Ordered Email** on Load Review opens a preview of the exact email and trailer picture. Nothing is sent until someone presses **Send email**. Ordering the load or changing its dates never sends.

- **Setup:** add addresses to **Load ordered: always send to** and **Load ordered: optional recipients** under Admin → Notifications → Recipient lists. Both start empty, so nothing can be sent before that.
- **Who can send:** staff, Management, Admin, or anyone allowed to change truck loads.
- **If the load changes after the preview opens**, CrossCut sends nothing and shows the updated preview.
- **Sending again** needs a tick in **Send it again**. The history shows earlier sends, who sent them and who received them.
- Everyone on one email can see the other addresses.
- The picture shows the same plan as Load Review. The browser draws the real sheds while the preview opens; if it cannot, the server draws the schematic. Cargo that is not on the plan is named, never drawn.
