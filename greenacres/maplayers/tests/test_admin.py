import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from maplayers.models import MapFeature, MapLayer

User = get_user_model()

SAMPLE_GEOJSON = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [-84.5, 33.9]},
            "properties": {"name": "Acme Sheds"},
        }
    ],
}


def _upload(data=None):
    return SimpleUploadedFile(
        "layer.geojson",
        json.dumps(data or SAMPLE_GEOJSON).encode("utf-8"),
        content_type="application/geo+json",
    )


class ImportGeoJsonViewTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="password"
        )
        self.plain_staff = User.objects.create_user(
            username="staff", email="staff@example.com", password="password", is_staff=True
        )
        self.import_url = reverse("admin:maplayers_maplayer_import_geojson")
        self.changelist_url = reverse("admin:maplayers_maplayer_changelist")

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(self.import_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_without_add_permission_is_forbidden(self):
        self.client.force_login(self.plain_staff)
        response = self.client.get(self.import_url)
        self.assertEqual(response.status_code, 403)

    def test_valid_post_creates_new_layer_and_features(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            self.import_url,
            {
                "target_layer": "",
                "new_layer_name": "Delivered Sheds",
                "description": "",
                "color": "#2563eb",
                "geojson_file": _upload(),
            },
        )
        self.assertRedirects(response, self.changelist_url)
        layer = MapLayer.objects.get(name="Delivered Sheds")
        self.assertEqual(layer.features.count(), 1)
        self.assertEqual(layer.source_filename, "layer.geojson")
        self.assertIsNotNone(layer.imported_at)
        self.assertEqual(layer.features.first().label, "Acme Sheds")

    def test_valid_post_appends_to_existing_layer(self):
        layer = MapLayer.objects.create(name="Competitor Sheds")
        MapFeature.objects.create(layer=layer, geometry={"type": "Point", "coordinates": [0, 0]})

        self.client.force_login(self.superuser)
        response = self.client.post(
            self.import_url,
            {
                "target_layer": layer.pk,
                "new_layer_name": "",
                "description": "",
                "color": "#2563eb",
                "geojson_file": _upload(),
            },
        )
        self.assertRedirects(response, self.changelist_url)
        layer.refresh_from_db()
        self.assertEqual(layer.features.count(), 2)

    def test_invalid_geojson_shows_error_and_does_not_create_layer(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            self.import_url,
            {
                "target_layer": "",
                "new_layer_name": "Bad Layer",
                "description": "",
                "color": "#2563eb",
                "geojson_file": _upload({"type": "NotAThing"}),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MapLayer.objects.filter(name="Bad Layer").exists())


class ExportGeoJsonActionTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="password"
        )
        self.client.force_login(self.superuser)
        self.changelist_url = reverse("admin:maplayers_maplayer_changelist")

    def test_single_layer_export_has_clean_feature_collection(self):
        layer = MapLayer.objects.create(name="Delivered Sheds")
        MapFeature.objects.create(
            layer=layer, geometry={"type": "Point", "coordinates": [1, 2]}, properties={"foo": "bar"}
        )
        response = self.client.post(
            self.changelist_url,
            {"action": "export_as_geojson", "_selected_action": [layer.pk]},
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(len(payload["features"]), 1)
        self.assertNotIn("__layer", payload["features"][0]["properties"])

    def test_multi_layer_export_stamps_layer_name(self):
        layer_a = MapLayer.objects.create(name="Delivered Sheds")
        layer_b = MapLayer.objects.create(name="Competitor Sheds")
        MapFeature.objects.create(layer=layer_a, geometry={"type": "Point", "coordinates": [1, 2]})
        MapFeature.objects.create(layer=layer_b, geometry={"type": "Point", "coordinates": [3, 4]})
        response = self.client.post(
            self.changelist_url,
            {"action": "export_as_geojson", "_selected_action": [layer_a.pk, layer_b.pk]},
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        layer_names = {feature["properties"]["__layer"] for feature in payload["features"]}
        self.assertEqual(layer_names, {"Delivered Sheds", "Competitor Sheds"})
