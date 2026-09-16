from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from maplayers.models import MapFeature, MapLayer


class ActiveLayersViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")

    def test_requires_login(self):
        response = self.client.get(reverse("maplayers_active_layers"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])

    def test_only_returns_active_layers(self):
        active = MapLayer.objects.create(name="Delivered Sheds", is_active=True)
        MapFeature.objects.create(
            layer=active, geometry={"type": "Point", "coordinates": [1, 2]}, label="Shed A"
        )
        MapLayer.objects.create(name="Retired Layer", is_active=False)

        self.client.force_login(self.user)
        response = self.client.get(reverse("maplayers_active_layers"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        names = [layer["name"] for layer in payload["layers"]]
        self.assertEqual(names, ["Delivered Sheds"])
        self.assertEqual(payload["layers"][0]["geojson"]["type"], "FeatureCollection")
        self.assertEqual(len(payload["layers"][0]["geojson"]["features"]), 1)
