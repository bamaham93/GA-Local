"""KIT status follows the actual option through Load Review and its SVG."""

import json
import os
import re

import pytest
from delivery.services.load_visualization import build_load_visualization
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import TestCase
from django.urls import reverse
from inventory.models import ExtraLoadItem, Shed, ShedOption, TruckLoad


class KitCargoMixin:
    def make_cargo(self):
        load = TruckLoad.objects.create(year=2026, load_number=650)

        def shed(serial, deck):
            return Shed.objects.create(
                serial=serial,
                width="10",
                length="8",
                style=Shed.Style.CLASSIC,
                siding_color="White",
                trim_color="Black",
                roofing_color="DBla",
                status=Shed.Status.ORDERED,
                load=load,
                planner_assigned_deck=deck,
            )

        kit = shed("KIT-OPTION", "top")
        kit.options.add(ShedOption.objects.create(name="Kit", code="SOBOS"))
        lower_kit = shed("LOWER-KIT", "lower")
        lower_kit.kit_width = "8"
        lower_kit.kit_length = "6"
        lower_kit.save(update_fields=["kit_width", "kit_length"])
        lower_kit.options.add(kit.options.get())
        regular = shed("REGULAR-KIT-TEXT", "lower")
        # Dimensions alone must not turn a regular shed into a kit.
        regular.kit_width = "4"
        regular.kit_length = "6"
        regular.save(update_fields=["kit_width", "kit_length"])
        cargo = ExtraLoadItem.objects.create(
            name="KIT cargo",
            width="4",
            length="6",
            load=load,
        )
        return load, kit, lower_kit, regular, cargo


@pytest.mark.fast
class KitPayloadTests(KitCargoMixin, TestCase):
    def test_actual_options_define_kit_status_without_changing_geometry(self):
        _, kit, lower_kit, regular, cargo = self.make_cargo()
        result = build_load_visualization([kit], [lower_kit, regular, cargo], [])
        top = result["decks"][0]["boxes"][0]
        lower = result["decks"][1]["boxes"]
        self.assertTrue(top["is_kit"])
        self.assertEqual(top["shed_size"], "10 x 8 ft")
        self.assertTrue(lower[0]["is_kit"])
        self.assertEqual(lower[0]["shed_size"], "8 x 6 ft")
        self.assertFalse(lower[1]["is_kit"])
        self.assertEqual(lower[1]["shed_size"], "10 x 8 ft")
        self.assertNotIn("is_kit", lower[2])
        self.assertEqual([box["x"] for box in lower], [0.5, 6.5, 14.5])

    def test_load_review_embeds_mixed_cargo_kit_status(self):
        load, _, _, _, _ = self.make_cargo()
        user = User.objects.create_user(username="payload-planner")
        self.client.force_login(user)
        response = self.client.get(reverse("review_load", args=[load.pk]))
        self.assertEqual(response.status_code, 200)
        match = re.search(
            r'<script id="load-visualization-data" type="application/json">(.*?)</script>',
            response.content.decode(),
            re.S,
        )
        self.assertIsNotNone(match)
        payload = json.loads(match.group(1))
        boxes = {
            box["label"]: box for deck in payload["decks"] for box in deck["boxes"]
        }
        self.assertTrue(boxes["KIT-OPTION"]["is_kit"])
        self.assertTrue(boxes["LOWER-KIT"]["is_kit"])
        self.assertFalse(boxes["REGULAR-KIT-TEXT"]["is_kit"])
        self.assertNotIn("is_kit", boxes["KIT cargo"])
        self.assertEqual(boxes["KIT-OPTION"]["shed_size"], "10 x 8 ft")


@pytest.mark.e2e
class KitLoadReviewBrowserTests(KitCargoMixin, StaticLiveServerTestCase):
    def test_mixed_load_shows_yellow_kit_labels_through_view_controls(self):
        from playwright.sync_api import sync_playwright

        load, _, _, _, _ = self.make_cargo()
        user = User.objects.create_user(username="kit-planner", password="test")
        self.client.force_login(user)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=os.environ.get("CROSSCUT_TEST_BROWSER_EXECUTABLE")
            )
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.context.add_cookies(
                [
                    {
                        "name": "sessionid",
                        "value": self.client.cookies["sessionid"].value,
                        "url": self.live_server_url,
                    }
                ]
            )
            response = page.goto(
                self.live_server_url + reverse("review_load", args=[load.pk])
            )
            self.assertEqual(response.status, 200)
            page.get_by_role("button", name="Schematic").click()
            canvas = page.locator("#load-visualization")

            def check_labels():
                blocks = canvas.locator('g[role="button"]')
                self.assertEqual(blocks.count(), 4)
                for serial in ("KIT-OPTION", "LOWER-KIT"):
                    block = blocks.filter(has=page.locator("tspan", has_text=serial))
                    self.assertEqual(block.locator("text").last.text_content(), "KIT")
                    self.assertIn(", KIT", block.get_attribute("aria-label"))
                    self.assertEqual(block.locator('rect[fill="#fff3cd"]').count(), 1)
                    # Read both rendered bounds atomically in SVG coordinates;
                    # asynchronous panels may shift the page between screen reads.
                    bounds = block.evaluate(
                        """element => {
                        const specs = element.querySelector('tspan:last-child').getBBox();
                        const badge = element.querySelector('text:last-child').getBBox();
                        return {specsBottom: specs.y + specs.height, badgeTop: badge.y};
                    }"""
                    )
                    self.assertGreater(bounds["badgeTop"], bounds["specsBottom"])
                regular = blocks.filter(
                    has=page.locator("tspan", has_text="REGULAR-KIT-TEXT")
                )
                self.assertEqual(regular.locator('rect[fill="#fff3cd"]').count(), 0)
                self.assertEqual(canvas.locator('rect[fill="#fff3cd"]').count(), 2)

            check_labels()
            for control in ("left", "right", "top", "bottom", "reset"):
                page.locator("#load-view-" + control).click()
                check_labels()
            canvas.hover()
            page.mouse.wheel(0, -120)
            check_labels()
            page.locator("#load-view-reset").click()
            page.screenshot(path="/tmp/issue650-kit-load-review.png", full_page=True)
            browser.close()
