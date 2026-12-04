from django.test import TestCase

from maplayers.models import MapFeature, MapLayer


class MapLayerModelTests(TestCase):
    def test_str_returns_name(self):
        layer = MapLayer.objects.create(name="Delivered Sheds")
        self.assertEqual(str(layer), "Delivered Sheds")


class MapFeatureModelTests(TestCase):
    def setUp(self):
        self.layer = MapLayer.objects.create(name="Competitor Sheds")

    def test_geometry_type_reads_from_geometry(self):
        feature = MapFeature.objects.create(
            layer=self.layer, geometry={"type": "Point", "coordinates": [1, 2]}
        )
        self.assertEqual(feature.geometry_type, "Point")

    def test_str_falls_back_to_layer_and_id_when_no_label(self):
        feature = MapFeature.objects.create(
            layer=self.layer, geometry={"type": "Point", "coordinates": [1, 2]}
        )
        self.assertIn("Competitor Sheds", str(feature))

    def test_str_uses_label_when_present(self):
        feature = MapFeature.objects.create(
            layer=self.layer,
            geometry={"type": "Point", "coordinates": [1, 2]},
            label="Acme Sheds #1",
        )
        self.assertEqual(str(feature), "Acme Sheds #1")
