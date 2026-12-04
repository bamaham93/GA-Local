import io
import json

from django.test import TestCase

from maplayers import geojson_io
from maplayers.models import MapLayer


def _file(data):
    return io.BytesIO(json.dumps(data).encode("utf-8"))


class DeriveLabelTests(TestCase):
    def test_prefers_name_over_other_keys(self):
        self.assertEqual(
            geojson_io.derive_label({"title": "T", "name": "N"}), "N"
        )

    def test_falls_back_through_key_list(self):
        self.assertEqual(geojson_io.derive_label({"Title": "Only this"}), "Only this")

    def test_returns_empty_when_no_match(self):
        self.assertEqual(geojson_io.derive_label({"foo": "bar"}), "")


class ParseGeoJsonTests(TestCase):
    def test_parses_feature_collection(self):
        data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-84.5, 33.9]},
                    "properties": {"name": "Acme Sheds"},
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-84.6, 34.0]},
                    "properties": {},
                },
            ],
        }
        features = geojson_io.parse_geojson(_file(data))
        self.assertEqual(len(features), 2)
        self.assertEqual(features[0].label, "Acme Sheds")
        self.assertEqual(features[1].label, "")

    def test_skips_malformed_features_but_keeps_valid_ones(self):
        data = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": {"type": "Point"}, "properties": {}},
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [1, 2]},
                    "properties": {"name": "Valid"},
                },
            ],
        }
        features = geojson_io.parse_geojson(_file(data))
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0].label, "Valid")

    def test_parses_bare_feature(self):
        data = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [1, 2]},
            "properties": {"name": "Solo"},
        }
        features = geojson_io.parse_geojson(_file(data))
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0].label, "Solo")

    def test_parses_bare_geometry(self):
        data = {"type": "Point", "coordinates": [1, 2]}
        features = geojson_io.parse_geojson(_file(data))
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0].properties, {})

    def test_raises_on_invalid_json(self):
        with self.assertRaises(ValueError):
            geojson_io.parse_geojson(io.BytesIO(b"not json"))

    def test_raises_on_unrecognized_type(self):
        with self.assertRaises(ValueError):
            geojson_io.parse_geojson(_file({"type": "NotAThing"}))

    def test_raises_when_feature_collection_has_no_usable_features(self):
        data = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {}}]}
        with self.assertRaises(ValueError):
            geojson_io.parse_geojson(_file(data))


class BuildFeatureCollectionTests(TestCase):
    def test_round_trips_feature_count_and_geometry(self):
        layer = MapLayer.objects.create(name="Round Trip")
        parsed = geojson_io.parse_geojson(
            _file(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [1, 2]},
                            "properties": {"name": "A"},
                        }
                    ],
                }
            )
        )
        geojson_io.save_import(layer, parsed)
        collection = geojson_io.build_feature_collection(layer.features.all())
        self.assertEqual(collection["type"], "FeatureCollection")
        self.assertEqual(len(collection["features"]), 1)
        self.assertEqual(collection["features"][0]["geometry"], {"type": "Point", "coordinates": [1, 2]})
        self.assertEqual(collection["features"][0]["properties"]["name"], "A")

    def test_stamp_layer_adds_layer_name(self):
        layer = MapLayer.objects.create(name="Stamped")
        parsed = geojson_io.parse_geojson(_file({"type": "Point", "coordinates": [1, 2]}))
        geojson_io.save_import(layer, parsed)
        collection = geojson_io.build_feature_collection(layer.features.all(), stamp_layer=True)
        self.assertEqual(collection["features"][0]["properties"]["__layer"], "Stamped")
