from decimal import Decimal

from django.test import TestCase
from delivery.services.load_planner import get_suggestions
from inventory.models import Shed, ShedHeightProfile, ShedOption


class LoadPlannerHeightSuggestionsTests(TestCase):
    def _create_shed(self, serial: str, *, width: str = "10") -> Shed:
        return Shed.objects.create(
            serial=serial,
            width=width,
            length="8",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )

    def test_suggestions_account_for_wall_raise_assignment_note(self):
        ShedHeightProfile.objects.update_or_create(
            style="M",
            defaults={"base_height_ft": Decimal("13.50")},
        )
        wall_raise = ShedOption.objects.create(name="Wall Raise", code="SORW")
        shed = self._create_shed("HEIGHT-001")
        shed.option_links.create(option=wall_raise, quantity=1, note='12" wall raise')

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_suggestions_account_for_wall_raise_assignment_without_inches(self):
        ShedHeightProfile.objects.update_or_create(
            style="M",
            defaults={"base_height_ft": Decimal("13.20")},
        )
        wall_raise = ShedOption.objects.create(name="Wall Raise", code="SORW")
        shed = self._create_shed("HEIGHT-002")
        shed.option_links.create(option=wall_raise, quantity=1, note="")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_width_specific_height_profile_is_used_over_style_default(self):
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("10.00")},
        )
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width="8",
            defaults={"base_height_ft": Decimal("14.10")},
        )
        shed = self._create_shed("HEIGHT-003", width="8")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_style_default_height_profile_used_when_width_profile_missing(self):
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        shed = self._create_shed("HEIGHT-004", width="12")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_decimal_inches_height_format_is_used_for_max_height_check(self):
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("13.60")},
        )
        cupola = ShedOption.objects.create(name="Cupola", code="CUP")
        shed = self._create_shed("HEIGHT-005", width="12")
        shed.option_links.create(option=cupola, quantity=1, note="")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertIn(shed, suggestions)
