import json
from dataclasses import dataclass

from .models import MapFeature, MapLayer

GEOMETRY_TYPES = {
    "Point",
    "MultiPoint",
    "LineString",
    "MultiLineString",
    "Polygon",
    "MultiPolygon",
    "GeometryCollection",
}

LABEL_KEYS = ("name", "Name", "NAME", "label", "Label", "title", "Title")


@dataclass(frozen=True)
class ParsedFeature:
    geometry: dict
    properties: dict
    label: str


def derive_label(properties: dict) -> str:
    for key in LABEL_KEYS:
        value = properties.get(key)
        if value:
            return str(value)
    return ""


def _is_valid_geometry(geometry) -> bool:
    if not isinstance(geometry, dict):
        return False
    geometry_type = geometry.get("type")
    if geometry_type not in GEOMETRY_TYPES:
        return False
    if geometry_type == "GeometryCollection":
        return isinstance(geometry.get("geometries"), list)
    return isinstance(geometry.get("coordinates"), list)


def _feature_from_geometry(geometry: dict, properties: dict | None = None) -> ParsedFeature | None:
    if not _is_valid_geometry(geometry):
        return None
    properties = properties or {}
    return ParsedFeature(geometry=geometry, properties=properties, label=derive_label(properties))


def parse_geojson(file_obj) -> list[ParsedFeature]:
    """Parse a FeatureCollection, a bare Feature, or a bare Geometry.

    All three are valid top-level GeoJSON documents. Malformed individual
    features inside a FeatureCollection are skipped rather than aborting the
    whole import; a totally invalid document raises ValueError.
    """
    raw = file_obj.read()
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig")

    try:
        data = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("That file is not valid JSON.") from exc

    if not isinstance(data, dict):
        raise ValueError("That file is not a GeoJSON object.")

    doc_type = data.get("type")

    if doc_type == "FeatureCollection":
        raw_features = data.get("features")
        if not isinstance(raw_features, list):
            raise ValueError('A FeatureCollection needs a "features" array.')
        features = []
        for entry in raw_features:
            if not isinstance(entry, dict):
                continue
            parsed = _feature_from_geometry(entry.get("geometry") or {}, entry.get("properties") or {})
            if parsed:
                features.append(parsed)
        if not features:
            raise ValueError("No usable features were found in that GeoJSON file.")
        return features

    if doc_type == "Feature":
        parsed = _feature_from_geometry(data.get("geometry") or {}, data.get("properties") or {})
        if not parsed:
            raise ValueError("That Feature has an invalid or missing geometry.")
        return [parsed]

    if doc_type in GEOMETRY_TYPES:
        parsed = _feature_from_geometry(data)
        if not parsed:
            raise ValueError("That geometry is missing its coordinates.")
        return [parsed]

    raise ValueError(
        'Unrecognized GeoJSON "type". Expected a FeatureCollection, Feature, or geometry.'
    )


def save_import(layer: MapLayer, parsed_features: list[ParsedFeature]) -> list[MapFeature]:
    features = MapFeature.objects.bulk_create(
        MapFeature(
            layer=layer,
            geometry=parsed.geometry,
            properties=parsed.properties,
            label=parsed.label,
        )
        for parsed in parsed_features
    )
    return features


def build_feature_collection(features_qs, *, stamp_layer: bool = False) -> dict:
    geojson_features = []
    for feature in features_qs:
        properties = dict(feature.properties or {})
        if stamp_layer:
            properties["__layer"] = feature.layer.name
        geojson_features.append(
            {
                "type": "Feature",
                "geometry": feature.geometry,
                "properties": properties,
            }
        )
    return {"type": "FeatureCollection", "features": geojson_features}
