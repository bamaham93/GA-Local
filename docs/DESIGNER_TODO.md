# 3D Designer — to do

Browser-only for now (nothing is stored on the server, no pricing).

- [ ] Replace `static/designer/logo.svg` (redrawn placeholder) with the real company logo.
- [ ] Fill in the Marietta phone and sales email in `designer/views.py` (`MARIETTA_CONTACT`); blank values are hidden.
- [ ] Lantz styles: Classic (9/12), Cape Cod (6.5/12) and A-Frame (5/12) are in; Monterey, Provincial, Quaker, Dutch Barn, Mini Barn, garages and Studio need drawings. Cape Cod and A-Frame dimensions beyond pitch are still LANCO placeholders.
- [ ] Confirm door opening height: the Classic drawing shows 3', 5' and 6' openings 60 in. tall (`OPENING_TYPES` in `openings.js`).
- [ ] Sizes per style, Lantz colors, and the remaining options in `data.js` (still LANCO placeholders).
- [ ] Other dormer types (Country Dormer is built from the Classic 10x20 drawing; defaults to 3 windows per row).
- [ ] Model UI: "Start from model" and "Save as model" using `blueprints.js` (`designToModel` / `modelToDesign`).
- [ ] Decide what gets persisted, then add models, a customer ID for saving, and server-side validation of door/window fit.
- [ ] Other structure kinds: add an entry to `STRUCTURES` in `blueprints.js` plus a builder alongside `shed.js`.
- [ ] Review the public `designer` URL name in `LoginRequiredByDefaultMiddleware` once data is stored on the server.
