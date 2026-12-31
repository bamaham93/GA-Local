# Backgrounds in the 3D viewers

`static/shed_designer/backdrops.js` draws every background in code. There are no picture files to license.

| Viewer | Choices | Default on screen | In saved output |
| --- | --- | --- | --- |
| 3D Designer | Fenced backyard, Open country, Wooded lot, Fall woods, Plain | Fenced backyard | Plain, unless **Include in pictures and PDFs** is checked |
| Load Review, Real shapes | Shipping yard on or off | On | Loading Guide and load email are always plain |
| 3D Site Prep | Backyard on or off | On | No export. Printing is plain |

- Each browser remembers its own choices. Nothing is saved with a design or a load.
- A background adds no lights and does not touch the shed, so siding and roof colors do not change.
- Things between the camera and the building are left out as the view turns.
- Load Review's flat views (side, front, top) and its bottom view are always plain.
- To add a backyard, add an entry to `BACKYARDS` and to `LOOKS`.
