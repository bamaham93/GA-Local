"""Local, versioned Census boundaries. No models, network or pricing writes."""

import json
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class BoundaryUnavailable(ValueError):
    pass


def geometry(value):
    # Keep native GIS imports out of ordinary POS startup and pricing.
    try:
        from django.contrib.gis.geos import GEOSGeometry
        from django.contrib.gis.geos.error import GEOSException

        shape = GEOSGeometry(json.dumps(value), srid=4326)
        if shape.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError("Only Polygon/MultiPolygon boundaries are supported.")
        if shape.empty or not shape.valid:
            raise ValueError("Boundary must be nonempty and valid.")
        west, south, east, north = shape.extent
        if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
            raise ValueError("Boundary coordinates must be WGS84 longitude/latitude.")
        return shape
    except (ImportError, OSError, ImproperlyConfigured) as exc:
        raise BoundaryUnavailable(
            "GEOS is unavailable; ZIP list selection still works."
        ) from exc
    except GEOSException as exc:
        raise ValueError("Invalid boundary geometry.") from exc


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
        return validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        raise BoundaryUnavailable(
            "Boundary dataset could not be loaded; ZIP list selection still works."
        ) from exc


def load():
    path = getattr(settings, "ZCTA_BOUNDARY_FILE", "")
    if not path:
        raise BoundaryUnavailable(
            "Boundary dataset is not configured; ZIP list selection still works."
        )
    try:
        stat = Path(path).stat()
        return _load(str(path), stat.st_mtime_ns, stat.st_size)
    except OSError as exc:
        raise BoundaryUnavailable(
            "Boundary file is unavailable; ZIP list selection still works."
        ) from exc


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


def geojson(rows):
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"zip": zip_code},
                "geometry": json.loads(
                    shape.simplify(0.0002, preserve_topology=True).geojson
                ),
            }
            for zip_code, shape in rows.items()
        ],
    }
