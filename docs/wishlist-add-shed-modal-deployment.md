# Wishlist Add Shed Modal: Deployment Isolation

## Intended change set

This UI change is intentionally limited to the following Wishlist application files:

1. `greenacres/templates/inventory/shed_form.html`
   - Show automatic serial generation by default and reveal manual entry only on request.
   - Make NED, Painted Siding, and LP Smart Siding large, clear switches.
   - Put Options immediately after Siding & Colors, followed by Schedule & Load.
2. `greenacres/inventory/forms.py`
   - Default newly opened Add Shed forms to To Order and the Lower deck without changing edits or submitted values.
3. `greenacres/templates/inventory/shed_option_formset.html`
   - Keep the panel title as the sole visible Options label.
4. `greenacres/templates/inventory/wishlist.html`
   - Add an Add Shed action next to the ordered-shed count above the table.
5. `greenacres/inventory/tests/test_forms.py`
   - Cover the new-shed status and deck defaults.
6. `greenacres/inventory/tests/test_modal_ids.py`
   - Cover the serial-entry controls, prominent boolean controls, and required panel order.

No migration, model, view, URL, dependency, or database change is part of this work.

## Safe promotion checklist

1. Review only the intended application files above (plus this note, if retained).
2. Commit the UI change on the branch intended for promotion; do not merge or
   deploy the unrelated dev checkout changes as part of it.
3. Merge or cherry-pick that focused commit into the `dev` branch.
4. Deploy only from a clean dev checkout. Commit or preserve unrelated work
   before using a deployment script that resets the checkout.
5. Apply the dev branch's pending migrations under the account that owns its
   database, then verify the Add Shed modal in dev.
6. Promote that same focused commit to production after approval.

## Verification completed

`greenacres/inventory/tests/test_auto_serial.py` and
`greenacres/inventory/tests/test_modal_ids.py` passed (11 tests total). The
auto-serial regression coverage confirms that a blank serial remains
auto-generated after this UI change.
