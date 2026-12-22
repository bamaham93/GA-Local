"""Local, versioned Census boundaries. No models, network or pricing writes."""

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class BoundaryUnavailable(ValueError):
    pass


@lru_cache(maxsize=1)
def geometry_backend():
    """Cache the fallback too. A failed GDAL import otherwise runs ldconfig
    and linker probes for every feature, viewport and lasso in the worker.
    """
    try:
        from django.contrib.gis.geos import GEOSGeometry
        from django.contrib.gis.geos.error import GEOSException
    except (ImportError, OSError, ImproperlyConfigured):
        # Binary Shapely wheels include GEOS and do not require GDAL.
        try:
            from shapely import from_geojson
            from shapely.errors import GEOSException as ShapeError
        except (ImportError, OSError) as exc:
            raise BoundaryUnavailable(
                "No supported geometry library is available."
            ) from exc
        return "Shapely", from_geojson, ShapeError
    return "GeoDjango", GEOSGeometry, GEOSException


def geometry(value):
    backend, parse, geometry_error = geometry_backend()
    if backend == "Shapely":
        try:
            shape = parse(json.dumps(value))
        except (ValueError, geometry_error) as exc:
            raise ValueError("Invalid boundary geometry.") from exc
        valid = shape is not None and not shape.is_empty and shape.is_valid
        extent = shape.bounds if valid else ()
    else:
        try:
            shape = parse(json.dumps(value), srid=4326)
        except geometry_error as exc:
            raise ValueError("Invalid boundary geometry.") from exc
        valid = not shape.empty and shape.valid
        extent = shape.extent if valid else ()
    if not valid or shape.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Boundary must be a nonempty valid polygon.")
    west, south, east, north = extent
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Boundary coordinates must be WGS84 longitude/latitude.")
    return shape


def validate(document):
    if not isinstance(document, dict):
        raise ValueError("Boundary document must be an object.")
    if document.get("type") != "FeatureCollection" or document.get("crs"):
        raise ValueError("Use a WGS84 GeoJSON FeatureCollection without a legacy CRS.")
    metadata = document.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("Boundary metadata must be an object.")
    if not all(
        isinstance(metadata.get(k), str) and metadata[k].strip()
        for k in ("release", "source", "region")
    ):
        raise ValueError("Boundary release, source and region metadata are required.")
    rows = {}
    if not isinstance(document.get("features"), list):
        raise ValueError("Boundary features must be a list.")
    for feature in document["features"]:
        if not isinstance(feature, dict) or not isinstance(
            feature.get("properties"), dict
        ):
            raise ValueError("Boundary feature must have properties.")
        zip_code = feature.get("properties", {}).get("zip")
        if not isinstance(zip_code, str) or not re.fullmatch(r"[0-9]{5}", zip_code):
            raise ValueError("ZCTA identifiers must be five-digit text ZIPs.")
        if zip_code in rows:
            raise ValueError("Duplicate ZCTA identifier.")
        rows[zip_code] = geometry(feature.get("geometry"))
    if not rows:
        raise ValueError("Boundary dataset is empty.")
    return metadata, rows


@lru_cache(maxsize=2)
def _load(path, mtime, size):
    try:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as source:
            return validate(json.load(source))
    except BoundaryUnavailable:
        raise
    except (ValueError, OSError, EOFError, TypeError, KeyError) as exc:
        raise BoundaryUnavailable(
            "Boundary dataset could not be loaded; ZIP list selection still works."
        ) from exc


def _source():
    path = getattr(settings, "ZCTA_BOUNDARY_FILE", "")
    if not path:
        raise BoundaryUnavailable(
            "Boundary dataset is not configured; ZIP list selection still works."
        )
    try:
        stat = Path(path).stat()
    except OSError as exc:
        raise BoundaryUnavailable(
            "Boundary file is unavailable; ZIP list selection still works."
        ) from exc
    return str(path), stat.st_mtime_ns, stat.st_size


def load():
    return _load(*_source())


def intersect(rows, bounds):
    """Reusable intersection; never assigns ZIPs or changes a rate."""
    west, south, east, north = bounds
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Invalid viewport.")
    viewport = geometry(
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [west, south],
                    [east, south],
                    [east, north],
                    [west, north],
                    [west, south],
                ]
            ],
        }
    )
    return {
        zip_code: shape
        for zip_code, shape in rows.items()
        if shape.intersects(viewport)
    }


# Display detail: simplification tolerance in degrees and coordinate decimals.
# Each tolerance is below one screen pixel at the zooms that use it.
DETAIL = {"fine": (0.0002, 5), "coarse": (0.002, 4)}


def _round(coordinates, digits):
    if isinstance(coordinates[0], (int, float)):
        return [round(value, digits) for value in coordinates]
    return [_round(part, digits) for part in coordinates]


@lru_cache(maxsize=16384)
def _shape_json(source, zip_code, detail):
    """Simplify each shape once per worker instead of on every map movement."""
    tolerance, digits = DETAIL[detail]
    shape = _geojson_shape(_load(*source)[1][zip_code], tolerance)
    return json.dumps(
        {
            "type": shape["type"],
            "coordinates": _round(shape["coordinates"], digits),
        },
        separators=(",", ":"),
    )


def viewport_json(bounds, detail, properties):
    """Serialized display shapes for a viewport. properties maps a ZIP to a dict."""
    if detail not in DETAIL:
        raise ValueError("Unknown boundary detail.")
    source = _source()
    metadata, rows = _load(*source)
    features = ",".join(
        '{"type":"Feature","properties":%s,"geometry":%s}'
        % (json.dumps(properties(code)), _shape_json(source, code, detail))
        for code in intersect(rows, bounds)
    )
    return '{"type":"FeatureCollection","metadata":%s,"features":[%s]}' % (
        json.dumps(metadata),
        features,
    )


def _geojson_shape(shape, tolerance=0.0002):
    simplified = shape.simplify(tolerance, preserve_topology=True)
    if hasattr(simplified, "__geo_interface__"):
        return simplified.__geo_interface__
    return json.loads(simplified.geojson)


def geojson(rows):
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"zip": zip_code},
                "geometry": _geojson_shape(shape),
            }
            for zip_code, shape in rows.items()
        ],
    }
