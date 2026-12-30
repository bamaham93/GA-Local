"""Invoice-style comparison and order readiness (issue #686, milestone 1).

All order details here are invented.
"""

from datetime import date

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from inventory.designer_layout import to_legacy
from inventory.floorplan_svg import floorplan_svg
from inventory.models import (
    FloorplanPlacement,
    OrderVerification,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from inventory.services.order_readiness import shed_readiness
from inventory.services.order_spec import (
    ATTACHED,
    MANUAL,
    PLACED,
    STANDARD,
    WHOLE_SHED,
    build_order_spec,
    placement_rule,
    spec_fingerprint,
)
from stores.models import Store


class OrderBase(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name="Test Lot", code="test-lot")
        self.user = User.objects.create_user(
            "checker", first_name="Pat", last_name="Lee"
        )
        self.user.groups.add(Group.objects.create(name="Store: Test Lot"))
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="ORD-1",
            width="10",
            length="16",
            style="AFram",
            status="toord",
            customer_code="TEST1",
            store=self.store,
            siding_color="Clay",
            trim_color="Whi",
            roofing_color="CGray",
            door_location="side",
        )
        self.url = reverse("order_verification", args=[self.shed.pk])

    def option(self, code, name, quantity=1, **extra):
        option, _ = ShedOption.objects.get_or_create(code=code, defaults={"name": name})
        return ShedOptionAssignment.objects.create(
            shed=self.shed, option=option, quantity=quantity, **extra
        )

    def place(self, assignment, wall, offset, index=1):
        return FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=assignment,
            placement_index=index,
            **to_legacy(wall, offset, 10, 16),
        )

    def check(self, key):
        shed = Shed.objects.get(pk=self.shed.pk)
        return next(c for c in shed_readiness(shed).checks if c.key == key)

    def answers(self, answer="matches", **extra):
        lines = build_order_spec(self.shed)
        return {
            "fingerprint": spec_fingerprint(self.shed),
            "invoice_number": "T-1001",
            **{f"answer-{line.key}": answer for line in lines},
            **extra,
        }


class SpecificationTests(OrderBase):
    def test_base_shed_comes_first_then_options_then_notes(self):
        self.option("SPODD5", "5ft Painted Door")
        self.option("SOW1827", "18x27 Window", 2, note="with grids")
        self.shed.notes = "Paint door SW 6258\nHinge left"
        self.shed.save()
        lines = build_order_spec(self.shed)
        self.assertEqual(
            [(line.quantity, line.item_id) for line in lines],
            [(1, "SPAF1016"), (1, "SPODD5"), (2, "SOW1827"), (1, "")],
        )
        self.assertIn("Siding: Painted, LP SmartSide, Clay", lines[0].details)
        self.assertEqual(lines[-1].details, ["Paint door SW 6258", "Hinge left"])

    def test_missing_facts_are_said_not_guessed(self):
        self.shed.roofing_color = ""
        text = " ".join(build_order_spec(self.shed)[0].details)
        self.assertIn("Roof: NOT SET", text)
        self.assertIn("Door color: not specified", text)

    def test_placement_rules_follow_the_catalog(self):
        for code, expected in (
            ("SOW1827", PLACED),
            ("SPODD5", PLACED),
            ("SOWB", ATTACHED),
            ("SOVS", ATTACHED),
            ("SOC21", STANDARD),
            ("SORV", STANDARD),
            ("SOTF", WHOLE_SHED),
            ("SPOBB", WHOLE_SHED),
            ("SOL4", MANUAL),
            ("MYSTERY", MANUAL),
        ):
            with self.subTest(code=code):
                self.assertEqual(
                    placement_rule(ShedOption(code=code, name="Any name")), expected
                )
        self.assertEqual(
            placement_rule(ShedOption(code="X9", name="Outlet", is_locatable=True)),
            PLACED,
        )

    def test_fingerprint_ignores_logistics_and_sees_construction(self):
        windows = self.option("SOW1827", "18x27 Window")
        before = spec_fingerprint(self.shed)
        self.shed.load = TruckLoad.objects.create(year=2026, load_number=1)
        self.shed.planner_assigned_deck = "top"
        self.shed.pickup_date = date(2026, 12, 30)
        self.shed.status = "ordd"
        self.shed.save()
        self.assertEqual(spec_fingerprint(self.shed), before)
        seen = {before}
        for change in (
            lambda: self.place(windows, "front", 3),
            lambda: ShedOptionAssignment.objects.update(quantity=2),
            lambda: Shed.objects.update(siding_color="Blue"),
            lambda: Shed.objects.update(notes="Raise header"),
        ):
            change()
            self.shed.refresh_from_db()
            seen.add(spec_fingerprint(self.shed))
        self.assertEqual(len(seen), 5)


class ReadinessTests(OrderBase):
    def test_unplaced_blocks_and_whole_shed_options_do_not(self):
        self.option("SOTF", "Treated Floor")
        self.assertEqual(self.check("placed").state, "na")
        windows = self.option("SOW1827", "18x27 Window", 2)
        self.place(windows, "front", 3)
        check = self.check("placed")
        self.assertEqual(check.state, "blocked")
        self.assertIn("(1 of 2)", check.detail)
        self.place(windows, "back", 0, index=2)
        self.assertEqual(self.check("placed").state, "ready")

    def test_position_left_outside_a_resized_shed_does_not_count(self):
        window = self.option("SOW1827", "18x27 Window")
        self.place(window, "right", 0)
        Shed.objects.filter(pk=self.shed.pk).update(length="12")
        self.assertEqual(self.check("placed").state, "blocked")

    def test_details_name_what_is_wrong(self):
        self.assertEqual(self.check("details").state, "ready")
        Shed.objects.update(siding_color="custom")
        self.assertEqual(self.check("details").state, "blocked")
        Shed.objects.update(notes="Siding SW 6258")
        self.assertEqual(self.check("details").state, "review")
        Shed.objects.update(siding_color="Clay", trim_color="")
        self.assertIn("Trim color is not set", self.check("details").detail)

    def test_stock_and_customer_paths_are_separate(self):
        self.assertEqual(self.check("verified").name, "Invoice verified")
        self.client.post(self.url, self.answers())
        self.assertEqual(self.check("verified").state, "ready")
        Shed.objects.update(customer_code="GAGA")
        self.shed.refresh_from_db()
        check = self.check("verified")
        self.assertEqual(
            (check.name, check.state), ("Stock specification reviewed", "review")
        )
        page = self.client.get(self.url)
        self.assertNotContains(page, "Invoice number")
        self.client.post(self.url, self.answers())
        record = OrderVerification.objects.first()
        self.assertEqual((record.basis, record.invoice_number), ("stock", ""))
        self.assertEqual(self.check("verified").state, "ready")
        Shed.objects.update(customer_code=None)
        self.assertEqual(self.check("verified").state, "blocked")

    def test_existing_ordering_still_works_when_not_ready(self):
        load = TruckLoad.objects.create(year=2026, load_number=9)
        Shed.objects.update(load=load)
        self.client.post(reverse("mark_load_ordered", args=[load.pk]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, "ordd")


class ComparisonTests(OrderBase):
    def test_works_without_an_imported_invoice_in_both_layouts(self):
        self.option("SOW1827", "18x27 Window", 2)
        page = self.client.get(self.url)
        for text in (
            "Quan",
            "SPAF1016",
            "SOW1827",
            "2 of 2 not placed",
            "not an invoice",
        ):
            self.assertContains(page, text)
        self.assertContains(
            self.client.get(self.url + "?layout=shipped"), "<th>Shipped</th>"
        )

    def test_match_is_recorded_with_what_was_seen(self):
        self.option("SOTF", "Treated Floor")
        response = self.client.post(self.url, self.answers(salesperson="R. Example"))
        self.assertRedirects(response, self.url)
        record = OrderVerification.objects.get()
        self.assertEqual((record.result, record.verified_by), ("matches", self.user))
        self.assertEqual(
            [line["item_id"] for line in record.specification], ["SPAF1016", "SOTF"]
        )
        self.assertIn("invoice T-1001 by Pat Lee", self.check("verified").detail)
        before = Shed.objects.filter(pk=self.shed.pk).values().get()
        self.assertEqual(before["status"], "toord")

    def test_differences_block_until_compared_again(self):
        data = self.answers()
        data["answer-base"] = "differs"
        data["comment-base"] = "Invoice says Barn Red"
        self.client.post(self.url, data)
        self.assertEqual(self.check("verified").state, "blocked")
        self.assertContains(self.client.get(self.url), "Invoice says Barn Red")
        self.client.post(self.url, self.answers(missing_from_crosscut="Ramp, 5 ft"))
        self.assertEqual(self.check("verified").state, "blocked")
        self.client.post(self.url, self.answers())
        self.assertEqual(self.check("verified").state, "ready")
        self.assertEqual(OrderVerification.objects.count(), 3)

    def test_edit_after_verification_asks_for_another_look(self):
        self.client.post(self.url, self.answers())
        Shed.objects.update(siding_color="Blue")
        check = self.check("verified")
        self.assertEqual(check.state, "review")
        self.assertIn("changed after Pat Lee", check.detail)
        # Old answers must not look like answers about the new specification.
        page = self.client.get(self.url)
        self.assertNotContains(page, 'value="matches" selected')

    def test_stale_or_incomplete_submissions_record_nothing(self):
        stale = self.answers()
        Shed.objects.update(trim_color="Blue")
        response = self.client.post(self.url, stale)
        self.assertContains(response, "changed after you opened", status_code=422)
        self.shed.refresh_from_db()
        for changes in (
            {"answer-base": ""},
            {"answer-base": "x"},
            {"invoice_number": ""},
        ):
            response = self.client.post(self.url, {**self.answers(), **changes})
            self.assertEqual(response.status_code, 422)
        self.assertFalse(OrderVerification.objects.exists())

    def test_placeholder_invoice_date_is_treated_as_unknown(self):
        self.client.post(self.url, self.answers(invoice_date="1899-12-30"))
        self.assertIsNone(OrderVerification.objects.get().invoice_date)

    def test_only_people_with_the_store_can_record(self):
        self.client.force_login(User.objects.create_user("outsider"))
        self.assertContains(self.client.get(self.url), "You need access")
        self.assertEqual(self.client.post(self.url, self.answers()).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertFalse(OrderVerification.objects.exists())

    def test_text_from_records_is_escaped(self):
        self.shed.notes = "<script>alert(1)</script>"
        self.shed.save()
        self.assertNotContains(self.client.get(self.url), "<script>alert(1)")

    def test_floorplan_on_the_page_is_the_buildsheet_drawing(self):
        window = self.option("SOW1827", "18x27 Window")
        empty = floorplan_svg(self.shed)
        self.place(window, "front", 5)
        drawn = floorplan_svg(Shed.objects.get(pk=self.shed.pk))
        self.assertNotEqual(empty, drawn)
        self.assertIn("<rect", drawn)
        # 13 ft of 16 from the left gable: right of the middle of a 300-wide drawing.
        x = float(drawn.split('<rect x="')[1].split('"')[0])
        self.assertGreater(x, 200)
        self.shed.width = "bad"
        self.assertEqual(floorplan_svg(self.shed), "")


class DashboardTests(OrderBase):
    def test_to_order_list_and_filter(self):
        Shed.objects.create(
            serial="OTHER", width="8", length="8", style="AFram", status="inv"
        )
        page = self.client.get(reverse("order_readiness"))
        self.assertContains(page, "ORD-1")
        self.assertNotContains(page, "OTHER")
        self.assertContains(page, "No load")
        page = self.client.get(reverse("order_readiness") + "?show=open")
        self.assertNotContains(page, "Nothing missing.")

    def test_order_readiness_is_a_tab_on_every_workspace_screen(self):
        load = TruckLoad.objects.create(year=2026, load_number=9)
        url = reverse("order_readiness")
        screens = [
            reverse("wishlist"),
            reverse("loads"),
            reverse("load_planning_dashboard"),
            reverse("extra_load_items_dashboard"),
            reverse("review_load", args=[load.pk]),
        ]
        for screen in screens:
            with self.subTest(screen=screen):
                self.assertContains(
                    self.client.get(screen),
                    f'<a class="nav-link" href="{url}">Order Readiness</a>',
                    html=True,
                )
        self.assertContains(
            self.client.get(url),
            f'<a class="nav-link active" aria-current="page" href="{url}">'
            "Order Readiness</a>",
            html=True,
        )

    def test_load_view_combines_the_load_and_its_sheds(self):
        load = TruckLoad.objects.create(year=2026, load_number=7)
        self.shed.load = load
        self.shed.save()
        Shed.objects.create(
            serial="INNER",
            width="8",
            length="8",
            style="AFram",
            status="toord",
            contained_in_shed=self.shed,
        )
        page = self.client.get(reverse("load_order_readiness", args=[load.pk]))
        self.assertContains(page, "INNER")
        checks = {c.key: c for c in page.context["load_readiness"].checks}
        self.assertEqual(checks["plan"].state, "ready")  # a height caution is text only
        Shed.objects.filter(serial="ORD-1").update(overall_height_override_inches=150)
        tall = self.client.get(reverse("load_order_readiness", args=[load.pk]))
        self.assertEqual(tall.context["load_readiness"].checks[0].state, "review")
        self.assertIn("ORD-1", checks["clamps"].detail)
        self.assertEqual(checks["pickup"].state, "review")
        self.assertEqual(checks["recipients"].state, "review")
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.planner_assigned_deck)
        self.assertContains(
            self.client.get(reverse("review_load", args=[load.pk])), "Order readiness"
        )
