# Order readiness and invoice comparison

Issue #686, milestone 1.

## Where to find it

- **Shed Orders → Order readiness**: every To Order shed, on a load or not.
- **Load Review → Order readiness**: the load's own checks and every shed on it, including sheds inside other sheds.
- **Compare order** on a To Order shed: CrossCut's record in invoice order, beside the saved floorplan.

**These checks only report.** Ordering, printing and loading work exactly as before, even when something is blocked.

## Comparing a shed with its invoice

The base shed is first, then each option, then the notes. Choose the column layout that matches the printed invoice. Give each line an answer and enter anything on the invoice that CrossCut lacks.

- **Matches** and **Doesn't apply** pass. Any other answer, or a missing item, records **Differences found** and blocks the shed until it is compared again.
- Nothing on the shed or the invoice is changed.
- CrossCut lists every door and window on its own line. Included items and credits are not worked out for you yet. Compare totals by kind.
- Wall height and roof pitch are CrossCut's standards for the style, not facts from the order.
- Do not enter addresses, phone numbers or payment details.

Stock sheds (customer ID `GAGA`) use **Stock specification reviewed**. They are never marked invoice verified.

**A comparison goes out of date** when size, style, trim level, colors, options, quantities, notes, customer ID or a saved position changes. Changing the load, deck, trailer, driver, dates, store or stage does not affect it.

## Checks

| Check | Ready when | Blocked when |
| --- | --- | --- |
| Invoice verified / Stock reviewed | A current comparison matches | Differences are recorded, or there is no customer ID |
| Construction details | Nothing is missing | A main color is missing, or a custom color is not described in the notes |
| Features placed | Every item that needs a position has a usable one | One or more is unplaced |
| Staff approval | Both existing reviews are recorded | Never |
| Final buildsheet | *Not tracked yet* | |
| Trailer plan | Everything fits and is placed | Cargo is unplaced or extends past the trailer |
| Roof clamps | Every shed on a deck has a decision | Never |

Doors, windows and options marked locatable need a position. Shutters and window boxes belong to another feature. Vents, cupolas and dormers have a standard position. Materials and upgrades apply to the whole shed. An option CrossCut has no rule for is labelled and does not block.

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

Invoice import and OCR, credits and package quantities, the 3D view inside this page, supplemental and manual buildsheets, frozen releases, and sending orders to the manufacturer.
