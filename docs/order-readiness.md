# Order readiness and invoice comparison

Issue #686, milestone 1 and the first part of milestone 4.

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

**All buildsheets for this load (PDF)** on the load's readiness page puts every shed's final sheet in one file. It is made fresh each time. It is not yet a frozen record of what was sent.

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

Invoice import and OCR, credits and package quantities, the 3D view inside this page, frozen releases, and sending orders to the manufacturer.
