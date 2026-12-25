# Shed loading policy

**Draft for operations review** · Fifth-wheel, two-deck trailers

The planner decides the final position of each shed and records the clamp decision. The driver should be able to match the trailer to the plan by serial number. Position 1 is closest to the hitch on each deck, regardless of how the diagram is rotated. Position numbers describe the finished load. The order in which the yard physically loads it depends on access and the unloading stops.

## Before assigning positions

1. Match the actual trailer to its profile. Check usable lengths in feet and the height of each deck above ground in inches. A profile change affects the current load and future selections. Other loads keep the dimensions they were assigned. The standard trailer uses the shared height settings.
2. Confirm every serial, roof material, shipped width, length and overall shed height. Use packed dimensions for kits and keep contained cargo with its parent. Account for loose parts and extra items. Resolve missing measurements and unplaced cargo before release.
3. Establish the unloading stops and any access constraints. Confirm the carrier can accommodate the proposed distribution, axle loads, route and clearances. CrossCut draws a schematic and does not calculate axle weights or certify a route.

## Plan from the hitch toward the rear

Choose a deck first. Within that deck, prefer a narrower or lower shed ahead of a larger one when that keeps the smaller roof visible and unloading access permits it. Compare actual width and roof height above ground. Floor area and length alone can be misleading. Use **Forward** or **Aft** to swap neighbors. A move leaves the clamp choice with the serial.

Check the space after adding eaves, clamp hardware, gaps and front clearance. Count top-deck spillover against lower-deck space only once. A red deck total means the allocation exceeds the deck. An overhang alert describes cargo extending past the trailer end. Resolve either condition before release. Never reduce a measured allowance just to make the drawing fit.

## Review each roof

These are proposed company rules for protecting shingle roofs. Confirm them with the manufacturer and carrier before adoption. Roof clamps are separate from the carrier’s cargo securement procedure.

| Condition | Planner action |
| --- | --- |
| Shingle roof on the top deck | Mark **Clamps required**. |
| First lower-deck shingle roof with no shielding shed ahead | Mark **Clamps required**. |
| A lower shingle roof projects past either side of the shed ahead or rises above its roofline | Mark **Clamps required**. |
| The entire lower shed sits behind a shed at least as wide, stays inside its side edges and rises no higher | Consider **No clamps** only after confirming full shielding and the approved roof procedure. This is also the possible exception when a top-deck shed shields the first lower shed. |
| Any dormer with shingles | Mark **Clamps required**, on the dormer's leading edge too. A dormer is never sheltered enough to go without. |
| Metal roof, kit, uncertain exposure, missing height or conflicting instructions | Leave **Review clamps** until the planner verifies the applicable procedure. Record the decision before handoff. |

Recheck the moved shed and any shed whose neighbor ahead changed. Recheck all roofs after changing trailers, deck assignments or heights. A saved decision records the planner's last choice. CrossCut never changes it automatically.

## Clamp suggestions in Load Review

Load Review suggests a decision for each shed from its real roof shape and the draft rules above. **The planner still decides.**

| Suggestion | When |
| --- | --- |
| **Clamps required** | A shingle roof on the top deck, with nothing ahead of it, with a kit or loose cargo directly ahead, with a dormer, or that sticks out past or above the shed directly ahead |
| **Review** | Metal roof, kit, unknown roof material or shape, or heights or facing that give different answers |
| **Review**, "looks sheltered" | No wider and no taller than the shed directly ahead. It becomes **Not required** only once this policy is approved (`POLICY` in `delivery/services/clamp_decisions.py`) |

- Only the shed directly ahead counts. For the first lower-deck shed, that is the last item on the top deck. Deck heights are included.
- Both the planned and the drawn height are tried. If they give different answers, the suggestion is **Review**. A height entered for the serial number settles it.
- Sheds are assumed to be centered on the trailer. Sizes include eaves. Differences of an inch or less are ignored because planned heights are whole inches.
- Choosing **No clamps** against **Clamps required** needs a reason.
- Every choice is kept with who made it, when, the suggestion shown and the policy version.
- A choice is marked **Recheck** when that shed, the item directly ahead, or the deck heights change. Choices made before this feature have no record, so they are not marked until someone chooses again.

A sheltered roof here means sheltered in this drawing. It is not a judgment about wind.

## Space between items

Load Review checks each pair of neighbors, hitch to rear, using the real roof ends. **It never changes the plan or reduces an allowance.**

Room needed, wall to wall: rear roof of the item ahead + front roof of the shed behind + its clamps, if marked + the gap.

| Result | Meaning |
| --- | --- |
| **Clear** | The planned room covers all of that. |
| **Measure eaves** | There may not be enough room, but a Signature shed's eaves have not been measured. |
| **Too tight** | Nothing touches, but the full gap or clamp room is not there, or no gap is planned. |
| **Would touch** | Two walls or roofs would meet. |
| **Past the trailer** | The last roof ends beyond the lower deck, counting the room needed ahead of it. |

- **Clamps go on the eaves**, on Signature and NED sheds alike, and only ever on leading edges. They are counted on the leading eave, outside the roof's own reach.
- **Signature eaves have not been measured.** Until they are, the planner allows none and the check compares against the Designer's drawing, about 7 in per end. Enter a figure for one load under **Edit length defaults**. Once confirmed, set `SIGNATURE_EAVES_INCHES` in `delivery/constraints.py` for every load, and correct the Designer's overhang if it differs.
- Where two roof edges are at different heights, the check may say how much closer the sheds could sit and still keep the full gap in every direction. It never says this for a clamped or undecided roof, a kit, an unknown shape or unmeasured eaves.
- Sheds are taken as centered. A porch counts toward its gable. Door hardware, gable vents and the size of the clamps themselves are not counted.

The drawing and the trailer totals still show a shed's clamp allowance behind it. The total is the same either way, except at the rear: clamps ahead of the last shed push its roof back by their length, and **Past the trailer** counts that.

## Example for the standard trailer

| Lower deck position | Serial | Shipped size | Decision |
| --- | --- | --- | --- |
| 1 · hitch end | LS264170 | 8 × 16 ft | Clamps required. It leads the lower deck. |
| 2 | LS264169 | 10 × 12 ft | Clamps required. It extends beyond the 8 ft shed. |
| 3 · rear end | LS264171 | 10 × 10 ft | Verify the roof material and peak relative to LS264169. Equal width alone does not establish shielding. |

With an empty top deck, two NED sheds and the standard allowances, the three sheds occupy 38 ft plus 28 in of eaves, 12 in of gaps, 6 in of front clearance and 12 in for the two marked clamps. That totals **42 ft 10 in** on a 43 ft lower deck. A third 6 in clamp allowance would put the allocation **4 in over**. Replan if needed.

## Driver handoff

Match the trailer and each serial to the diagram, working from the hitch toward the rear on each deck. Confirm the marked roof protection and actual clearances. If a serial, dimension or clamp decision differs, or any decision remains open, stop and have the planner correct the plan. Follow the carrier’s inspection and securement procedures before departure and in transit.

[FMCSA guidance on driver responsibility and cargo inspection](https://www.fmcsa.dot.gov/regulations/question-4-there-requirement-driver-must-personally-load-block-brace-and-tie-down-cargo)
