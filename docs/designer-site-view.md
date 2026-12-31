# Site view in the 3D Designer

The Site view shows the shed being designed on a gravel pad in a sloping yard. It replaces the separate
3D Site Prep page. `/pos/site-prep/` redirects to `/designer/?view=site`.

- **Pad size:** the gravel extends 6 inches past the shed on every side at the top of the pile, then slopes
  out. A porch counts as part of the shed. Change `PAD_MARGIN` in `static/shed_designer/site.js`.
- **Drop:** measured across the shed, along its length or width depending on which way the yard falls.
- **Stages:** Original yard, Cutaway and Finished, with an optional retaining wall for reference.
- **Extra charge message:** shown above 12 inches of drop. Change `EXTRA_CHARGE_ABOVE` in `site-panel.js`.
- **Not saved:** the slope settings last until the page is closed. They are not part of a design, link or PDF.

`site.js` works out the ground and gravel, `site-panel.js` runs the controls, and `shed.js` shows them.
