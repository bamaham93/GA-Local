# 3D Designer — to do

Browser-only for now (nothing is stored on the server, no pricing).

- [ ] Replace `static/designer/logo.svg` (redrawn placeholder) with the real company logo.
- [ ] Fill in the Marietta phone and sales email in `designer/views.py` (`MARIETTA_CONTACT`); blank values are hidden.
- [ ] Replace and rename styles and options in `static/designer/data.js`.
- [ ] Model UI: "Start from model" and "Save as model" using `blueprints.js` (`designToModel` / `modelToDesign`).
- [ ] Decide what gets persisted, then add models, a customer ID for saving, and server-side validation of door/window fit.
- [ ] Other structure kinds: add an entry to `STRUCTURES` in `blueprints.js` plus a builder alongside `shed.js`.
- [ ] Review the public `designer` URL name in `LoginRequiredByDefaultMiddleware` once data is stored on the server.
