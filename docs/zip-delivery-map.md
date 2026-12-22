# ZIP delivery group map

Open **Management → ZIP Delivery Groups**. Only members of the Django
`Management` group can use this editor, the boundaries endpoint or the detail
pages. Staff and superuser status alone do not grant access. Existing URLs work. Click outlines or use the searchable checkbox list; selection
works without a polygon (including 28903) and retains text ZIPs/leading zeroes.
Select up to 500 ZIPs, choose an existing group, Preview, then explicitly Save.
Cancel/reload before Save makes no changes. A signed, user-bound preview expires
in 30 minutes. A stale assignment rejects the entire batch, including earlier
updates in that transaction. A move changes the delivery group and clears only the
custom delivery prices explicitly selected for removal. Site prep is independent.

The initial view is Marietta (33.9526, -84.5499), zoom 11, with a Marietta marker,
ZIP/group hover tooltips, current-group fills and a legend. This reuses the Logistics
Flow Map's Leaflet 1.9.4 with [USGS The National Map](https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer) tiles. If the first tiles fail, the background is removed and the ZIP layer stays interactive. USGS tiles stop at zoom 16 and are enlarged beyond that. Selected areas have a magenta inset edge. The panel above the map shows the
most recently clicked ZIP. Detail links open in new tabs to preserve selection.
The offline `zipcodes` package supplies a primary postal city and state, which
may differ from municipal boundaries. Missing names do not prevent reassignment.
An area without a delivery record can be inspected but cannot be assigned here.

ZIP details allow a single reassignment via the same preview. Group details
show shared prices and member ZIPs. Admin edit links require the corresponding
staff and change permissions.

Use the mouse wheel over the map to zoom. **Full screen** shows the map with its
ZIP details, lasso tools and legend. Escape or **Exit full screen** returns to the
page. Browsers without full screen support fill the window instead. Leaving full
screen cancels an unfinished lasso.

The map requests boundaries slightly beyond the view and keeps them, so moving
within a loaded area makes no request. Below zoom 10 it asks for `detail=coarse`.
Each worker simplifies a shape once per detail level, and responses are gzipped.
Lasso selection always uses the full stored boundaries.

**Draw lasso** adds configured ZIPs to the selection. The default requires the
entire stored boundary, including detached pieces, to fit within the drawing.
Greedy includes any intersection, even a touch. Escape cancels a drawing.
The outline closes automatically. Avoid crossing the line.

Management can edit shared prices from the legend or set specific ZIP prices
from ZIP details. Blank ZIP prices inherit the group. Zero means free delivery.
Blank group prices mean unavailable. The review for a move or shared price edit
lists all affected overrides. Keep is the default. Clear all can be adjusted per
price before saving. CSV imports and admin group changes retain ZIP overrides.

Apply POS migration 0006 before serving the updated app. Custom rates are stored
in integer cents by delivery type. Offline snapshots use negative, snapshot-only
group IDs for customized matrices so existing group lookups see effective prices.
Refresh offline data after changing prices.

## Default coverage

With an unset or blank `ZCTA_BOUNDARY_FILE`, CrossCut loads the bundled
`greenacres/pos/data/marietta-2020.geojson.gz`. It includes 882 complete
2020 Census ZCTAs intersecting the Marietta region. Outside that area the
ZIP list still works. An explicit file takes precedence. If that file
is unreadable, the editor reports the failure instead of silently changing coverage.

The bundled extract was retrieved December 22, 2026 from the TIGERweb layer
below using its /query endpoint with f=geojson, geometry=-86.6,32.4,-82.5,35.6,
geometryType=esriGeometryEnvelope, inSR=4326, spatialRel=esriSpatialRelIntersects,
outFields=ZCTA5, outSR=4326, returnGeometry=true and maxAllowableOffset=0.0003.
An independent returnCountOnly query matched all 882 features. The source
properties were normalized to a text zip and release metadata added before
offline preparation with --repair-invalid. Metadata records 77 repairs. The
prepared GeoJSON was compressed with gzip, mtime=0. Uncompressed SHA-256 is
`362ef8e9c193df8262b7a30bcb1e787aa79a89595602665d3aa6ebdd42a63943`.

## Optional expanded Southeast coverage

The source is the [official Census TIGERweb 2020 ZCTA layer](https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer/2).
It describes the January 1, 2020 vintage. ZCTAs approximate ZIP areas and do not
include every delivery ZIP. The regional selection is the explicit Southeast
longitude/latitude envelope **-91,24,-75,40** (including adjacent border areas,
not a state-filtered Georgia dataset). Complete intersecting shapes are retained.

From the repo root with the repo Python environment:

```sh
python manage.py prepare_zcta_boundaries --repair-invalid --release census2020-tigerweb-20261213 --output /path/to/data/zcta-southeast-20261213.geojson
```

This is an operator preparation command, never a request-time download. It queries
regional object IDs, downloads bounded batches, requests WGS84 (`outSR=4326`),
checks completeness and the source's five-character `ZCTA5` schema, validates every
Polygon/MultiPolygon with GeoDjango GEOS, simplifies with topology preservation,
then validates again and atomically replaces the output only after success.
The official regional data includes invalid self-intersections. `--repair-invalid`
explicitly applies GEOS `make_valid`, retaining all polygonal components (degenerate
non-area line remnants are excluded). Repaired ZIPs and original validity reasons
are recorded in metadata; offline repaired input also records its SHA-256. Review
that audit list with the artifact. Without this flag invalid topology is rejected
and an existing output file remains unchanged. Runtime loading always rejects
invalid topology; it never repairs data or assignments. GEOS 3.8+ is required for
`make_valid`.
Metadata includes the release, source, source vintage description, region and
retrieval time. Record the printed SHA-256 with the immutable release artifact.
Keep/version that artifact outside Git; do not vendor the full US dataset.
The `Current` endpoint can change: archive each artifact and its checksum rather
than assuming a later rerun produces identical bytes.

Offline validation/installation of an archived artifact uses the same command:

```sh
python manage.py prepare_zcta_boundaries --input /archive/zcta-southeast-20261213.geojson --output /path/to/data/zcta-southeast-20261213.geojson
```

Give the application service read access to the prepared artifact.
Configure `ZCTA_BOUNDARY_FILE` to that absolute local filename using the normal
environment/configuration process, then restart through the normal deployment
process. Do not point it at a URL. A new versioned path is preferred for refresh;
mtime/size changes also invalidate the process cache. Disabling/removing/replacing
boundary data never writes a database row. No SQLite spatial extension or schema
migration is needed. The small `pos/fixtures/zcta_test.geojson` file is synthetic
and for offline smoke tests only, not a real regional dataset.

## Native GIS and release checks

Production deployment installs Python requirements, probes GeoDjango and,
on Debian hosts with missing native libraries, attempts to install
`libgeos-dev` and `libgdal-dev` through non-interactive sudo. Both Windows
and production run `python manage.py check_zip_map` before migration. This
loads the boundary file visible to the deployment process, checks Marietta
30064 and reports the backend, counts and elapsed time. If system package
installation fails, a working Shapely fallback can still pass. If validation
fails, deployment stops. If the service has a separate environment, run the
same command with its settings to verify a custom data path.

The geometry backend is selected once per worker, including when GeoDjango
cannot find GDAL. Restart workers after changing native libraries or paths.
The map uses GeoDjango when available. Without the native Django GIS libraries,
it can read and query the same file using Shapely's bundled GEOS wheel.
Install the updated requirements on each host. For the full preparation
workflow with topology repair, install GEOS and GDAL. Django imports
GDAL from its GEOS module and uses OGR for GeoJSON parsing/serialization. SpatiaLite
and PostGIS are not required. GIS imports are lazy;
missing both geometry engines or missing data produces a map-layer message with working list selection. POS
lookup/calculation and the editor remain available without the layer. Invalid
geometry, non-polygons, projected CRS, duplicate/non-text ZIPs and missing release
metadata are rejected. `pos.zcta.intersect` is a reusable read-only viewport query;
it never chooses or assigns a price group. GeoJSON uses WGS84 longitude/latitude
and preserves multipart areas.

- **CI (Ubuntu/Python 3.14):** the workflow explicitly installs `libgeos-dev libgdal-dev`.
  Fixture parse, multipart, intersection/non-intersection, unmatched ZIP, malformed
  data and missing-native-library fallback tests run in the ordinary suite. Browser
  coverage uses test data and enters through the Management menu.
- **Windows dev:** install matching-architecture GEOS and GDAL (e.g. OSGeo4W), ensure its
  dependent DLL directory is on the service process PATH, and optionally set
  `GEOS_LIBRARY_PATH` to the full `geos_c.dll` path and `GDAL_LIBRARY_PATH` to
  the installed GDAL DLL (its versioned filename varies) before starting Django. Use the
  same Python architecture as the DLL. Run the offline command above using the
  fixture into a temporary output file and the targeted test below. This Linux
  task does not establish Windows native-library availability.
- **Raspberry Pi/Debian:** install `libgeos-dev libgdal-dev` through the normal provisioning
  process. If discovery requires it, set `GEOS_LIBRARY_PATH` to the actual installed
  `libgeos_c.so` path and `GDAL_LIBRARY_PATH` to the installed `libgdal.so` path
  (check the OS/architecture; do not copy Linux x86 paths).
  Run the same offline fixture command and targeted test on the Pi. The release
  must report Pi verification separately; a Linux cloud pass does not verify it.

```sh
python -m pytest -q greenacres/webtools/tests/test_zip_delivery_map.py greenacres/pos/tests.py
python -m pytest -q -m 'ultra_fast or fast'
python -m pytest -q e2e_tests/test_zip_delivery_map.py
```

Before production promotion, verify the **actual deployed dev app** at the current
candidate: local regional data loads, Marietta outlines/tooltip/legend appear,
select one ZIP and a batch (include a polygonless ZIP), Preview then Save, reload
and confirm map/list/POS prices agree. Check cancel, invalid batch, denied user,
unselected rows, rates and site-prep settings. Use designated test data; do not
modify live assignments just to test. A successful dev CI/deployment job alone
does not establish this GIS load/save/reload gate. Hold main when it cannot be
verified. Use standard deployment workflows; no manual live deployment/settings
writes are part of this change.
