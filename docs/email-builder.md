# Emails and People

Issues #590 (Phase 4) and #686. **Management → Emails and People**, for Management and Admin.

## How it fits together

- **People** can be in any number of **categories**. Sales, Marketing, Transport/Operations, Back Office and Shop are there to start.
- An **email** goes out when something happens in CrossCut, to the categories you choose.
- Each **section** of it goes to everyone on that email, or only to some categories. A section is your own text, details from CrossCut, or an attachment.

People whose sections are identical share one email and can see each other. Anyone with different sections gets a separate email.

Someone in two categories gets one email with the sections of both.

## Emails you can build

| Sent when | Offers |
| --- | --- |
| Load ordered from the shop | Buildsheets, Loading Brief, release note, shed list or details, extra items, shade structures |
| Loading Brief for a driver | The same, without buildsheets or the note |
| Shed sold | Sale details |

Several emails can use the same event. Set Tag, digest, listings and backup emails still work the older way.

## Turning on the load order email

Both starting emails are **off**. Until you turn one on, ordering works as before.

1. **People:** check everyone's category. The shop has to be in **Shop**.
2. **Emails → Load order:** adjust it, then **Send me a test**.
3. Turn it on and save.

Turning it off brings the older order email back.

## Ordering

**Order this load** makes every email first, then sends the shop's. If the shop's email fails, nothing else goes out and the load is not marked. After that, a failed copy never undoes the order, and **Send this one again** resends only that copy.

- Clear a name to leave someone out this time.
- **Add someone just this once** sends only the sections you tick. They are not saved.
- Anyone who gets buildsheets for a revision is told so, whatever sections the email has.

## Loading Briefs near pickup

For a driver who did not get the brief with the order. **Loading Brief timing** sets how many days before pickup it is due, and one of:

- **Remind me, and I send it** (to start). A notice appears, and the load screens list what is due.
- **Send it automatically.** The 7:30 AM Eastern check sends a driver's first brief for a load.

Either way:

- A due day on a weekend moves to the Friday before.
- Only ordered loads count.
- Without a driver, or a driver email, you get a reminder.
- If the trailer plan changes after the driver got the brief, you get a reminder. Updates are never automatic.

Only a browser can draw the real sheds. CrossCut keeps the drawing from the order page, the Loading Brief page or the Loading Guide. If the plan changed since, an automatic brief uses the block drawing.

## The older lists

Migration `notifications.0007` copied recipient lists, Set Tag and digest recipients, and truck drivers into People. **Nothing was removed.** The older emails still read the older lists, so until they move over, change an address in both places.

## For developers

- `<app>/email_content.py` registers what an event offers (`EmailSource`): fill-ins, parts and sample data.
- `notifications/compose.py` decides who gets what and renders it. Previews and sends use the same function.
- `NotificationDelivery.rule_key` is `<prefix>:<email>:<section IDs>`. The shop's order keeps `load-order`, because revisions depend on it.
- Drawings are in `ORDER_PACKET_DIR/pictures/<load>/`. Only the newest set is kept.
