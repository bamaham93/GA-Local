# Order readiness and invoice comparison

Issue #686, milestones 1, 6 and parts of 4 and 7.

## Where to find it

- **Shed Orders → Order readiness**: every To Order shed, on a load or not.
- **Load Review → Order readiness**: the load's own checks and every shed on it, including sheds inside other sheds.
- **Compare order** on a To Order shed: CrossCut's record in invoice order, beside the saved floorplan.

**These checks only report.** Ordering, printing and loading work exactly as before, even with a problem open.

## Comparing a shed with its invoice

The base shed is first, then each option, then the notes. Choose the column layout that matches the printed invoice. Give each line an answer and enter anything on the invoice that CrossCut lacks.

- **Matches** and **Doesn't apply** pass. Any other answer, or a missing item, records **Differences found**, a problem until it is compared again.
- Nothing on the shed or the invoice is changed.
- CrossCut lists every door and window on its own line. Included items and credits are not worked out for you yet. Compare totals by kind.
- Wall height and roof pitch are CrossCut's standards for the style, not facts from the order.
- Do not enter addresses, phone numbers or payment details.

Stock sheds (customer ID `GAGA`) use **Stock specification reviewed**. They are never marked invoice verified.

**A comparison goes out of date** when size, style, trim level, colors, options, quantities, notes, customer ID or a saved position changes. Changing the load, deck, trailer, driver, dates, store or stage does not affect it.

## Going ahead with something open

A check never stops anyone. **Go ahead anyway** records who, when and why, and the check shows **Going ahead**. Pick a reason:

- **CrossCut can't handle this yet.** Name what it couldn't do. It goes on the running list.
- **It's right as it is.**
- **Handled outside CrossCut.**

A note covers the problem as it read at the time. If the problem changes, the check opens again. For the comparison and hand-drawn sheets, any change to the shed opens it again. **Undo** reopens it by hand.

## Hand-drawn sheets

**Buildsheet** on a shed takes a PDF or photo, up to 10 pages. It either replaces CrossCut's buildsheet or follows it as extra pages.

- **Every Buildsheet link prints the final version**, including a hand-drawn one. CrossCut's own stays available on that page.
- Replacing the buildsheet needs a name for what CrossCut couldn't do.
- If the shed changes after the upload, the check asks whether the sheet is still right.
- Old sheets are kept. Markings made on a tablet are kept; links and scripts are removed.
- Files are stored in the database, so they need a login and are in every backup. Each is limited to 4 MB because the weekly backup is emailed.

**All buildsheets for this load (PDF)** on the load's readiness page puts every shed's final sheet in one file. It is made fresh each time. Release the load to keep an exact copy.

## Release and order

**Release and order** is on Load Review and on the load's readiness page. The two steps are separate.

**A release is a log entry, not a lock.** It records what was decided at that moment. The load and its sheds stay editable, so there is nothing to unlock. When something changes, release again. Earlier releases stay in the history.

**1. Release the packet.** Saves one PDF: a cover page, then every shed's final buildsheet. It sends nothing and changes no shed or load. Open problems need a note, either one each in Order readiness or one reason for all of them. Only notes made in Order readiness reach the running list.

**2. Order this load.** Emails that exact PDF and marks the load ordered. If the email fails, or its outcome is unknown, nothing is marked.

**Ordering the old way still works**, with or without a release. **Mark Load Ordered** sends nothing.

- If a shed, a hand-drawn sheet, a pickup date or the load's sheds change after a release, the page says what is different and the order button waits for a new release. Trailer, driver and deck plans do not matter.
- **Revisions.** A release made after the load was ordered replaces the whole packet. The cover says REVISION, tells the shop to throw the old sheets away, lists what changed and what was taken off, and puts changed sheets first. "What changed" is required.
- Releasing again before anything is ordered is not a revision.
- Sending again always needs a second yes. A double click sends once.
- Dates follow your computer's time zone.

**With the email builder on** (see [`email-builder.md`](email-builder.md)), step 2 sends the shop, back office and transport their own emails together.

**Setup for the older single email:** in the admin, add the shop's address to **Shed orders: always send to**, then turn on **Order to shed manufacturer** under Notification rules. It starts turned off. Everyone on the email can see the other addresses.

**Where packets are kept:** `ORDER_PACKET_DIR`, normally `greenacres/order_packets/` on the server. Each is checked against its saved fingerprint before it is opened or sent. Nothing deletes them. They are **not in the emailed database backup**, which would outgrow its limit. A packet ordered by email is also in the sender's Sent mail.

## The running list

**What CrossCut couldn't do** counts each named problem across notes and hand-drawn sheets, most frequent first. Staff and managers can link a fix, mark it fixed, or combine two names for the same thing. A fixed problem comes back if someone reports it again.

Checks passed over for other reasons are counted below it. One that keeps coming up may be too strict.

## Checks

| Check | Ready when | A problem when |
| --- | --- | --- |
| Invoice verified / Stock reviewed | A current comparison matches | Differences are recorded, or there is no customer ID |
| Construction details | Nothing is missing | A main color is missing, or a custom color is not described in the notes |
| Features placed | Every item that needs a position has a usable one | One or more is unplaced |
| Staff approval | Both existing reviews are recorded | Never |
| Buildsheet | CrossCut's own is used, or a hand-drawn sheet is newer than the last change | Never |
| Trailer plan | Everything fits and is placed | Cargo is unplaced or extends past the trailer |
| Roof clamps | Every shed on a deck has a decision | Never |

Doors, windows and options marked locatable need a position. Shutters and window boxes belong to another feature. Vents, cupolas and dormers have a standard position. Materials and upgrades apply to the whole shed. An option CrossCut has no rule for is labelled and is not a problem.

The two staff reviews do not expire when a shed changes. The comparison does.

## Who can do what

Any signed-in user can view. Recording needs access to the shed's store, or Management or Admin. Records are kept and are read-only in the admin.

## Sources of truth

| Subject | Source |
| --- | --- |
| Prices, payments, the commercial order | EBMS |
| What will be built, and where features go | CrossCut |
| Shape and size estimates | `docs/shed-geometry.md` |

## Not built yet

Invoice import and OCR, credits and package quantities, the 3D view inside this page, choosing recipients by manufacturer, and recording the shop's reply.
