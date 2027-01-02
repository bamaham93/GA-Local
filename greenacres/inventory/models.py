# file: inventory/models.py
"""
Refactor: dict-based choices → Django TextChoices / IntegerChoices

Benefits:
- Safer comparisons: use Shed.Style.DBARN instead of magic strings.
- Autocomplete + static checking in IDEs.
- get_FOO_display() keeps working, labels defined in one place.
- Backward-compatible: stored values are identical to prior keys.

Migration plan:
1) Replace old dict `choices` with enums below (values unchanged).
2) Run:  python manage.py makemigrations && python manage.py migrate
3) Update code to compare using enums, e.g., Shed.objects.filter(status=Shed.Status.INVENTORY)

NOTE: Width/Length remain CharField with TextChoices for a minimal migration.
      If/when you want true numeric fields, we can switch to PositiveSmallIntegerField + IntegerChoices in a follow-up.
"""
from __future__ import annotations

import logging
from decimal import Decimal

from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_lifecycle import (
    AFTER_SAVE,
    AFTER_UPDATE,
    BEFORE_UPDATE,
    LifecycleModelMixin,
    hook,
)

from .designer_option_mapping import designer_mapping_choices

logger = logging.getLogger(__name__)

from .set_tag_models import (  # noqa: E402,F401
    SetTagAuditSnapshot,
    SetTagCollection,
    SetTagEmailRecipient,
    SetTagItem,
    SetTagPhotoRoot,
    SetTagSale,
)


def _proper_case(s: str) -> str:
    return " ".join(w.capitalize() for w in s.strip().split())


def build_sold_email_context(shed) -> dict[str, object]:
    color_rows = [
        ("Siding", shed.get_siding_color_display() if shed.siding_color else None),
        ("Trim", shed.get_trim_color_display() if shed.trim_color else None),
        ("Roof", shed.get_roofing_color_display() if shed.roofing_color else None),
    ]
    return {
        "sender_name": "Jacob",
        "serial_number": shed.serial,
        "year": f"{timezone.localdate().year}",
        "customer_code": shed.customer_code or "N/A",
        "size_style": f"{shed.width}x{shed.length} {shed.get_style_display()}",
        "color_rows": [(label, value) for label, value in color_rows if value],
        "website_url": shed.website_url,
        "website_image_url": shed.website_image_url,
    }


def build_sold_email_text(context: dict[str, object]) -> str:
    lines = []
    if context.get("is_test_notification"):
        lines.extend(
            [
                "TEST NOTIFICATION - do not update the website, marketing workflow, or shed status.",
                "",
            ]
        )
    elif context.get("is_test_email"):
        lines.extend(
            [
                "TEST EMAIL - do not update the website, marketing workflow, or shed status.",
                "",
            ]
        )
    lines.extend([f"We've sold shed {context['serial_number']}", ""])
    customer_code = context.get("customer_code")
    if customer_code and customer_code != "N/A":
        lines.append(f"Customer Code: {customer_code}")
    size_style = context.get("size_style")
    if size_style:
        lines.append(f"Size / Style: {size_style}")
    color_rows = context.get("color_rows") or []
    if color_rows:
        lines.append("Colors:")
        lines.extend(f"- {label}: {value}" for label, value in color_rows)
    website_url = context.get("website_url")
    if website_url:
        lines.append(f"Website Listing: {website_url}")
    else:
        lines.append("Website Listing: Not on website")
    website_image_url = context.get("website_image_url")
    if website_image_url:
        lines.append(f"Thumbnail: {website_image_url}")
    lines.extend(
        [
            "",
            "Thanks, and keep up the good work!",
            "",
            f"© {context['year']} Green Acres Outdoor Living. All rights reserved.",
        ]
    )
    return "\n".join(lines)


class ChecklistVariant(models.TextChoices):
    ORDERED_SHED = "ordered_shed", _("Ordered Shed")
    STOCK_SHED = "stock_shed", _("Stock Shed")
    BUILD_ON_SITE = "build_on_site", _("Build On Site")
    CLW_STRUCTURE = "clw_structure", _("CLW Structure")


class TrailerProfile(models.Model):
    """Reusable fifth-wheel step-deck dimensions, copied onto a load when chosen."""

    name = models.CharField(max_length=80, unique=True)
    top_length_ft = models.DecimalField(max_digits=5, decimal_places=2)
    lower_length_ft = models.DecimalField(max_digits=5, decimal_places=2)
    top_height_inches = models.PositiveSmallIntegerField()
    lower_height_inches = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    top_length_ft__gt=0,
                    lower_length_ft__gt=0,
                    top_height_inches__gt=0,
                    lower_height_inches__gt=0,
                ),
                name="positive_trailer_dimensions",
            ),
        ]

    def __str__(self):
        return self.name

    def snapshot(self):
        return {
            "id": self.pk,
            "name": self.name,
            "top_length_ft": str(self.top_length_ft),
            "lower_length_ft": str(self.lower_length_ft),
            "top_height_inches": self.top_height_inches,
            "lower_height_inches": self.lower_height_inches,
        }


class TruckLoadDriver(models.Model):
    """Admin-managed driver roster independent of CrossCut user accounts."""

    display_name = models.CharField(max_length=120)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_name", "pk"]

    def __str__(self):
        return self.display_name


class TruckLoad(LifecycleModelMixin, models.Model):
    year = models.IntegerField()
    load_number = models.IntegerField()
    ordered = models.BooleanField(default=False)
    order_date = models.DateField(null=True, blank=True)
    pickup_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, null=True)
    driver = models.ForeignKey(
        TruckLoadDriver,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="loads",
    )
    item_configs = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Per-item load configuration (e.g., clamps_required). Format: "
            "{'shed_<id>': {'clamps_required': true}, ...}"
        ),
    )
    current_lane = models.ForeignKey(
        "delivery.LogisticsLane",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="current_loads",
        help_text="Last operator-confirmed logistics lane; this is illustrative, not GPS.",
    )
    lane_updated_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.year} Load #{self.load_number}"

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"{self.year}-{self.load_number}"

    class Meta:
        ordering = ["-year", "-load_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["year", "load_number"], name="uniq_truckload_year_number"
            ),
            models.CheckConstraint(
                name="chk_received_after_pickup",
                condition=(
                    models.Q(received_date__isnull=True)
                    | (
                        models.Q(pickup_date__isnull=False)
                        & models.Q(pickup_date__lte=models.F("received_date"))
                    )
                ),
            ),
        ]
        indexes = [
            models.Index(fields=["order_date"], name="inventory_t_order__20fa7b_idx"),
            models.Index(fields=["pickup_date"]),
            models.Index(fields=["received_date"]),
        ]

    def sheds_have_arrived(self) -> bool:
        """True when some shed has arrived and none is still on its way.

        Moving the last shed back to To Order or the Wish List is not an arrival.
        """
        statuses = set(
            Shed.objects.filter(
                Q(load=self) | Q(contained_in_shed__load=self)
            ).values_list("status", flat=True)
        )
        on_the_way = {Shed.Status.ORDERED, Shed.Status.TO_ORDER}
        arrived = {Shed.Status.INVENTORY, Shed.Status.SOLD}
        return bool(statuses & arrived) and not statuses & on_the_way

    def mark_received(self) -> bool:
        """Close the load today. The one way to do it, so it always ends the same.

        A load needs a pickup date first. Without one it stays open.
        """
        if self.pickup_date is None:
            return False
        self.received_date = max(timezone.localdate(), self.pickup_date)
        self.current_lane = None
        self.lane_updated_at = timezone.now()
        self.save(update_fields=["received_date", "current_lane", "lane_updated_at"])
        return True

    # -------------------------------------------------------------------------
    # Hooks
    # -------------------------------------------------------------------------

    @hook(BEFORE_UPDATE)
    def _capture_dates_before_update(self) -> None:
        """
        Capture the current DB value of pickup_date before saving.

        This mirrors the original pre_save signal approach: querying the DB for
        the authoritative old value rather than relying on the in-memory
        initial_value(), which is only reset on transaction commit and therefore
        unreliable inside Django TestCase transactions.
        """
        try:
            self._pre_update_pickup_date = (
                TruckLoad.objects.filter(pk=self.pk)
                .values_list("pickup_date", flat=True)
                .get()
            )
            self._pre_update_order_date = (
                TruckLoad.objects.filter(pk=self.pk)
                .values_list("order_date", flat=True)
                .get()
            )
            self._pre_update_received_date = (
                TruckLoad.objects.filter(pk=self.pk)
                .values_list("received_date", flat=True)
                .get()
            )
        except TruckLoad.DoesNotExist:
            self._pre_update_pickup_date = None
            self._pre_update_order_date = None
            self._pre_update_received_date = None

    @hook(AFTER_UPDATE)
    def _propagate_pickup_date(self) -> None:
        """
        When the load's pickup_date is set or changed, push it to its sheds:
        - Set/changed: update sheds whose pickup_date is NULL or matches the old date.
        - Cleared: clear pickup_date only on sheds that exactly matched the old date.
        """
        new_date = self.pickup_date
        old_date = getattr(self, "_pre_update_pickup_date", None)

        if new_date == old_date:
            return  # pickup_date did not actually change

        if new_date and new_date != old_date:
            (
                Shed.objects.filter(load=self)
                .filter(Q(pickup_date__isnull=True) | Q(pickup_date=old_date))
                .update(pickup_date=new_date)
            )
        elif new_date is None and old_date is not None:
            Shed.objects.filter(load=self, pickup_date=old_date).update(
                pickup_date=None
            )

    @hook(AFTER_UPDATE)
    def _propagate_order_date(self) -> None:
        """
        When the load's order_date is set or changed, push it to structures:
        - Set/changed: update structures whose order_date is NULL or matches the old date.
        - Cleared: clear order_date only on structures that exactly matched the old date.

        ExtraLoadItem records intentionally do not receive this date.
        """
        if not self.ordered:
            return

        new_date = self.order_date
        old_date = getattr(self, "_pre_update_order_date", None)

        if new_date == old_date:
            return

        shed_scope = Q(load=self) | Q(contained_in_shed__load=self)
        shade_scope = Q(load=self) | Q(contained_in_shed__load=self)

        if new_date and new_date != old_date:
            (
                Shed.objects.filter(shed_scope)
                .filter(Q(order_date__isnull=True) | Q(order_date=old_date))
                .update(order_date=new_date)
            )
            (
                ShadeStructure.objects.filter(shade_scope)
                .filter(Q(order_date__isnull=True) | Q(order_date=old_date))
                .update(order_date=new_date)
            )
        elif new_date is None and old_date is not None:
            Shed.objects.filter(shed_scope, order_date=old_date).update(order_date=None)
            ShadeStructure.objects.filter(shade_scope, order_date=old_date).update(
                order_date=None
            )

    @hook(AFTER_UPDATE)
    def _notify_when_received(self) -> None:
        """Publish once when a load transitions from unreceived to received."""
        old_date = getattr(self, "_pre_update_received_date", None)
        if old_date is not None or self.received_date is None:
            return

        from inventory.services.operational_notifications import notify_load_received

        notify_load_received(self)

    @hook(AFTER_SAVE)
    def _sync_calendar_events(self) -> None:
        """Keep CalendarEvent records in sync after any TruckLoad save."""
        from schedule.services import sync_events_for_truckload

        sync_events_for_truckload(self)


class HistoricalInventoryItem(models.Model):
    """Historical inventory reference data imported from legacy EBMS exports."""

    vendor_code = models.CharField(max_length=30, blank=True, db_index=True)
    serial_number = models.CharField(max_length=30, db_index=True)
    raw_description = models.TextField(blank=True)
    date_purchased_from_vendor = models.DateField(null=True, blank=True, db_index=True)
    customer_code = models.CharField(max_length=30, blank=True, db_index=True)
    status = models.CharField(max_length=30, blank=True, db_index=True)
    product_category = models.CharField(max_length=50, blank=True, db_index=True)
    material = models.CharField(max_length=50, blank=True, db_index=True)
    width = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    length = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    parsed_attributes = models.JSONField(default=dict, blank=True)
    duplicate_key = models.CharField(max_length=64, blank=True, db_index=True)
    source_row_number = models.PositiveIntegerField(null=True, blank=True)
    source_name = models.CharField(max_length=120, blank=True, default="")
    imported_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["serial_number"]
        indexes = [
            models.Index(fields=["vendor_code", "serial_number"]),
            models.Index(fields=["customer_code", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                Lower("serial_number"),
                name="uniq_historical_inventory_serial_ci",
            )
        ]

    def save(self, *args, **kwargs):
        if self.vendor_code:
            self.vendor_code = self.vendor_code.strip().upper()
        if self.serial_number:
            self.serial_number = self.serial_number.strip().upper()
        if self.customer_code:
            self.customer_code = self.customer_code.strip().upper()
        if self.status:
            self.status = _proper_case(self.status)
        if self.product_category:
            self.product_category = _proper_case(self.product_category)
        if self.material:
            self.material = _proper_case(self.material)
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.serial_number


class WindowGridColor(models.TextChoices):
    WHITE = "Whi", _("White")
    BROWN = "Brown", _("Brown")
    BLACK = "Black", _("Black")


class Shed(LifecycleModelMixin, models.Model):
    WindowGridColor = WindowGridColor

    # === Choices as enums ====================================================
    class Width(models.TextChoices):
        W6 = "6", "6"
        W8 = "8", "8"
        W10 = "10", "10"
        W12 = "12", "12"
        W14 = "14", "14"
        W20 = "20", "20"
        W24 = "24", "24"

    class Length(models.TextChoices):
        L6 = "6", "6"
        L8 = "8", "8"
        L10 = "10", "10"
        L12 = "12", "12"
        L14 = "14", "14"
        L16 = "16", "16"
        L18 = "18", "18"
        L20 = "20", "20"
        L22 = "22", "22"
        L24 = "24", "24"
        L26 = "26", "26"
        L28 = "28", "28"
        L30 = "30", "30"
        L32 = "32", "32"
        L34 = "34", "34"
        L36 = "36", "36"

    class Style(models.TextChoices):
        MONTEREY = "M", _("Monterey")
        CAPE_COD = "CC", _("Cape Cod")
        A_FRAME = "AFram", _("A-Frame")
        CLASSIC = "Class", _("Classic")
        PROVINCIAL = "Prov", _("Provincial")
        QUAKER = "Quak", _("Quaker")
        DUTCH_BARN = "DBarn", _("Dutch Barn")
        MINI_BARN = "MBarn", _("Mini Barn")
        A_FRAME_GARAGE = "AGar", _("A-Frame Garage")
        CAPE_COD_GARAGE = "CGar", _("Cape Cod Garage")
        DUTCH_BARN_GARAGE = "DBGar", _("Dutch Barn Garage")
        DOUBLE_WIDE_GARAGE = "DWGar", _("Double-Wide Garage")
        CLASSIC_GARAGE = "ClassGar", _("Classic Garage")
        STUDIO = "stu", _("Studio")

    class Status(models.TextChoices):
        WISH_LIST = "wl", _("Wish List")
        TO_ORDER = "toord", _("To Order")
        ORDERED = "ordd", _("Ordered")
        INVENTORY = "inv", _("Inventory")
        SOLD = "sold", _("Sold")

    class SaleType(models.TextChoices):
        UNKNOWN = "unknown", _("Unknown")
        STOCK = "stock", _("Stock sale")
        CUSTOMER_ORDER = "customer_order", _("Customer order")

    class Siding(models.TextChoices):
        VINYL = "v", _("Vinyl")
        PAINTED = "p", _("Painted")

    class DoorLocation(models.TextChoices):
        GABLE = "gable", _("Gable")
        SIDE = "side", _("Side")
        BOTH = "both", _("Both")

    class Color(models.TextChoices):
        IRON_ORE = "IrOre", _("Iron Ore")
        BURNISHED_SLATE = "BuSla", _(" Burnished Slate")  # label kept as-is
        BARN_RED = "BRed", _("Barn Red")
        BLUE = "Blue", _("Blue")
        BROWN = "Brown", _("Brown")
        AVOCADO = "Avoc", _("Avocado")
        BUCKSKIN = "BSkin", _("Buckskin")
        TURF_GREEN = "TGree", _("Turf Green")
        CLAY = "Clay", _("Clay")
        LIGHT_GRAY = "LGray", _("Light Gray")
        SANDSTONE = "SStne", _("Sandstone")
        DAWN_GRAY = "DGray", _("Dawn Gray")
        NAVAJO_WHITE = "NWhi", _("Navajo White")
        BLACK = "Black", _("Black")
        WHITE = "Whi", _("White")
        BEIGE = "beig", _("Beige")
        KHAKI = "Khaki", _("Khaki")
        ANTIQUE_IVORY = "aivory", _("Antique Ivory")
        PRAIRIE_WHEAT = "pwheat", _("Prairie Wheat")
        CLASSIC_LINEN = "clinen", _("Classic Linen")
        SLATE = "slate", _("Slate")
        HERITAGE_GRAY = "hgray", _("Heritage Gray")
        SLATE_BLUE = "sblue", _("Slate Blue")
        SAGE_GREEN = "sgreen", _("Sage Green")
        CUSTOM = "custom", _("Custom")

    # Colors available only on vinyl-sided sheds
    VINYL_ONLY_COLORS = frozenset(
        {
            Color.BEIGE,
            Color.KHAKI,
            Color.ANTIQUE_IVORY,
            Color.PRAIRIE_WHEAT,
            Color.CLASSIC_LINEN,
            Color.SLATE,
            Color.HERITAGE_GRAY,
            Color.SLATE_BLUE,
            Color.SAGE_GREEN,
        }
    )

    class RoofingColor(models.TextChoices):
        DUAL_BLACK = "DBla", _("Dual Black")
        DUAL_BROWN = "DBro", _("Dual Brown")
        CHARCOAL_GRAY = "CGray", _("Charcoal Gray")
        DUAL_GRAY = "DGray", _("Dual Gray")
        GREEN = "Gree", _("Green")
        WEATHER_WOOD = "WWood", _("Weather Wood")
        CEDAR = "Cedar", _("Cedar")
        DRIFT_WOOD = "dwood", _("Drift Wood")
        METAL_BLACK = "mbla", _("Metal - Black")
        METAL_BRONZE = "mbro", _("Metal - Bronze")
        METAL_SLATE_BLUE = "msblu", _("Metal - Slate Blue")
        METAL_GALLERY_BLUE = "mgblu", _("Metal - Gallery Blue")
        METAL_DARK_BLUE = "mdblu", _("Metal - Dark Blue")
        METAL_BEIGE = "mbeig", _("Metal - Beige")
        METAL_DOUBLE_DIPPED_GALVANIZED = "mgalv", _("Metal - Double-Dipped Galvanized")
        METAL_GALVALUME = "mgalvu", _("Metal - Galvalume")
        METAL_G90_GALVANIZED = "mgal", _("Metal - G-90 Galvanized")
        METAL_BRIGHT_WHITE = "mbwhi", _("Metal - Bright White")
        METAL_TAN = "mtan", _("Metal - Tan")
        METAL_BONE_WHITE = "mbowhi", _("Metal - Bone White")
        METAL_SCARLET_RED = "msred", _("Metal - Scarlet Red")
        METAL_COLONIAL_RED = "mcred", _("Metal - Colonial Red")
        METAL_BARN_RED = "mbred", _("Metal - Barn Red")
        METAL_LIGHT_STONE = "mls", _("Metal - Light Stone")
        METAL_PATINA_GREEN = "mpg", _("Metal - Patina Green")
        METAL_FOREST_GREEN = "mfg", _("Metal - Forest Green")
        METAL_EVERGREEN = "meg", _("Metal - Evergreen")
        METAL_AVOCADO_GREEN = "mag", _("Metal - Avocado Green")
        METAL_PEWTER_GRAY = "mpgre", _("Metal - Pewter Gray")
        METAL_CHARCOAL = "mchar", _("Metal - Charcoal")
        METAL_ASH_GRAY = "magray", _("Metal - Ash Gray")
        METAL_GOLD = "mgold", _("Metal - Gold")
        METAL_COPPER_PENNY = "mcp", _("Metal - Copper Penny")
        METAL_CLAY = "mcla", _("Metal - Clay")
        METAL_BURGUNDY = "mburg", _("Metal - Burgundy")
        METAL_BROWN = "mbrow", _("Metal - Brown")
        CUSTOM = "custom", _("Custom")

    # === Fields ==============================================================
    serial = models.CharField(max_length=10, db_index=True, blank=True)
    customer_code = models.CharField(
        null=True, blank=True, max_length=10, db_index=True
    )
    sale_type = models.CharField(
        max_length=14, choices=SaleType.choices, default=SaleType.UNKNOWN
    )

    width = models.CharField(max_length=5, choices=Width.choices, db_index=True)
    length = models.CharField(max_length=5, choices=Length.choices, db_index=True)
    style = models.CharField(max_length=10, choices=Style.choices, db_index=True)

    ned = models.BooleanField(default=False, name="NED")  # keep as-is for now

    siding_painted = models.BooleanField(default=True)
    lp_smart_siding = models.BooleanField(default=True)
    siding_color = models.CharField(max_length=10, choices=Color.choices, db_index=True)
    trim_color = models.CharField(max_length=10, choices=Color.choices, db_index=True)
    window_trim_color = models.CharField(
        max_length=10,
        choices=Color.choices,
        blank=True,
        null=True,
        help_text="Window trim color. Leave blank for no window trim (default for Mini Barns).",
    )
    window_grid_color = models.CharField(
        max_length=10,
        choices=WindowGridColor.choices,
        blank=True,
        default="",
        help_text="Window grid color, separate from window trim.",
    )
    shutter_color = models.CharField(
        max_length=10, choices=Color.choices, blank=True, null=True
    )
    door_color = models.CharField(
        max_length=10, choices=Color.choices, blank=True, null=True
    )
    roofing_color = models.CharField(
        max_length=10, choices=RoofingColor.choices, db_index=True
    )
    siding_custom_paint_code = models.TextField(blank=True, default="")
    siding_custom_paint_name = models.TextField(blank=True, default="")
    trim_custom_paint_code = models.TextField(blank=True, default="")
    trim_custom_paint_name = models.TextField(blank=True, default="")
    window_trim_custom_paint_code = models.TextField(blank=True, default="")
    window_trim_custom_paint_name = models.TextField(blank=True, default="")
    shutter_custom_paint_code = models.TextField(blank=True, default="")
    shutter_custom_paint_name = models.TextField(blank=True, default="")
    door_custom_paint_code = models.TextField(blank=True, default="")
    door_custom_paint_name = models.TextField(blank=True, default="")
    roofing_custom_paint_code = models.TextField(blank=True, default="")
    roofing_custom_paint_name = models.TextField(blank=True, default="")

    door_location = models.CharField(
        max_length=10,
        choices=DoorLocation.choices,
        blank=True,
        null=True,
        db_index=True,
    )

    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)
    checklist_type = models.CharField(
        max_length=50,
        choices=ChecklistVariant.choices,
        default=ChecklistVariant.ORDERED_SHED,
        db_index=True,
        help_text="Checklist workflow variant for this shed.",
    )

    options = models.ManyToManyField(
        "inventory.ShedOption",
        through="inventory.ShedOptionAssignment",
        related_name="sheds",
        blank=True,
    )

    load = models.ForeignKey(
        "TruckLoad",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    manufacturer = models.ForeignKey(
        "leadtime.Manufacturer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sheds",
        help_text="Vendor that built this shed. The logistics map can infer legacy LS and GR serials.",
    )
    notes = models.TextField(null=True, blank=True)
    overall_height_override_inches = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Exact overall height for this shed, including all selected options.",
    )
    height_override_note = models.CharField(max_length=240, blank=True, default="")
    order_date = models.DateField(blank=True, null=True)
    pickup_date = models.DateField(blank=True, null=True)

    # Review system
    reviewed_by_1 = models.ForeignKey(
        User,
        null=True,
        blank=True,
        related_name="shed_review_1",
        on_delete=models.SET_NULL,
    )
    reviewed_at_1 = models.DateTimeField(null=True, blank=True, editable=False)

    reviewed_by_2 = models.ForeignKey(
        User,
        null=True,
        blank=True,
        related_name="shed_review_2",
        on_delete=models.SET_NULL,
    )
    reviewed_at_2 = models.DateTimeField(null=True, blank=True, editable=False)

    planner_assigned_deck = models.CharField(
        max_length=5,
        choices=[("top", "Top"), ("lower", "Lower")],
        blank=True,
        null=True,
        help_text="Manual override for load planning",
    )

    website_url = models.URLField(
        blank=True,
        null=True,
        help_text="URL of this shed on the Green Acres website, populated when matched during a web comparison.",
    )
    website_image_url = models.URLField(
        blank=True,
        null=True,
        help_text="Thumbnail image URL for this shed on the Green Acres website, populated when matched during a web comparison.",
    )
    website_regular_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Retail price shown struck through on the website listing (or the only price when not on sale).",
    )
    website_sale_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Sale price shown on the website listing; empty when the shed is not on sale.",
    )
    website_price_checked_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text="When the website prices were last read for this shed.",
    )

    # Kit fields
    kit_width = models.CharField(
        max_length=5,
        blank=True,
        null=True,
        help_text="Kit width (if different from shed width) for load planning",
    )
    kit_length = models.CharField(
        max_length=5,
        blank=True,
        null=True,
        help_text="Kit length (if different from shed length) for load planning",
    )

    # Container relationship - for when a kit shed is shipped inside another shed
    contained_in_shed = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="contained_items",
        help_text="The built shed that contains this kit shed during shipping",
    )

    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="The store this shed belongs to.",
    )

    current_lot_zone = models.ForeignKey(
        "lot.LotZone",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sheds",
        help_text="The lot zone where this shed is currently located.",
    )
    current_lot_position = models.CharField(
        max_length=50,
        blank=True,
        help_text="Optional free-text position within the lot zone (e.g. row/slot).",
    )

    class Meta:
        indexes = [
            # Composite index for common ordering pattern (status, then serial)
            models.Index(fields=["status", "serial"]),
            # Composite index for lifecycle lists by status and pickup date
            models.Index(fields=["status", "pickup_date"]),
            # Composite index for review queues filtering by status and load
            models.Index(fields=["status", "load"]),
            # Composite index for location filters in inventory explorer
            models.Index(fields=["status", "door_location"]),
            # Index for customer code lookups
            models.Index(fields=["customer_code"]),
            # Index for load filtering (null checks, foreign key lookups)
            models.Index(fields=["load"]),
            # Index for roofing color filtering in inventory explorer
            models.Index(fields=["roofing_color"]),
            # Index for pickup date ordering in sold shed reports
            models.Index(fields=["pickup_date"]),
            # Index for order date queries
            models.Index(fields=["order_date"]),
        ]

    @hook(BEFORE_UPDATE)
    def _invalidate_custom_paint_review(self):
        from .custom_paint import PAINT_COMPONENTS

        names = [
            f"{part}_custom_paint_{suffix}"
            for part, _, _ in PAINT_COMPONENTS
            for suffix in ("code", "name")
        ]
        names += [f"{part}_color" for part, _, _ in PAINT_COMPONENTS]
        names.append("window_grid_color")
        if any(self.has_changed(name) for name in names):
            self.reviewed_by_1 = self.reviewed_by_2 = None
            self.reviewed_at_1 = self.reviewed_at_2 = None

    @property
    def reviewer_1_initials(self) -> str:
        if self.reviewed_by_1:
            name = self.reviewed_by_1.get_full_name() or self.reviewed_by_1.username
            return "".join([part[0].upper() for part in name.split() if part])
        return ""

    @property
    def reviewer_2_initials(self) -> str:
        if self.reviewed_by_2:
            name = self.reviewed_by_2.get_full_name() or self.reviewed_by_2.username
            return "".join([part[0].upper() for part in name.split() if part])
        return ""

    def is_fully_reviewed(self) -> bool:
        return bool(self.reviewed_by_1 and self.reviewed_by_2)

    @property
    def website_price(self):
        """The price a customer pays on the website: the sale price when there is one."""
        if self.website_sale_price is not None:
            return self.website_sale_price
        return self.website_regular_price

    @property
    def is_kit(self) -> bool:
        """
        Check if this shed is a kit shed.
        A shed is considered a kit if it has a ShedOption whose name equals "kit"
        (case-insensitive) or code="SOBOS".

        When `options` have been prefetched (via `prefetch_related("options")`),
        this property computes the result from the in-memory prefetched data to
        avoid extra database queries. Otherwise, it falls back to a database
        query on the related manager.
        """
        # Use prefetched options if available to avoid per-access database queries.
        prefetched = getattr(self, "_prefetched_objects_cache", None)
        if prefetched is not None and "options" in prefetched:
            for option in prefetched["options"]:
                name = getattr(option, "name", "") or ""
                code = getattr(option, "code", "") or ""
                if name.lower() == "kit" or code == "SOBOS":
                    return True
            return False

        # Fallback: query the database via the related manager.
        return self.options.filter(
            models.Q(name__iexact="kit") | models.Q(code="SOBOS")
        ).exists()

    @classmethod
    def generate_next_serial(cls, year: int = None, store_number: str = "4") -> str:
        """
        Generate the next serial number in the format: LS{YY}{STORE}{NNN}
        Example: LS264021 (LS + year 26 + store 4 + shed 021)

        Args:
            year: The year to use (defaults to current year)
            store_number: The store number (defaults to "4")

        Returns:
            The next available serial number

        Note:
            This method has a potential race condition if multiple sheds are created
            concurrently. Consider adding a unique constraint on the serial field
            and implementing retry logic if needed in high-concurrency scenarios.
        """
        if year is None:
            year = timezone.localdate().year

        year_suffix = str(year)[-2:]  # Last 2 digits of year
        prefix = f"LS{year_suffix}{store_number}"
        prefix_len = len(prefix)

        # Find all sheds for this year and store, then find the highest number
        # Using startswith since serials are normalized to uppercase on save
        existing_sheds = cls.objects.filter(
            serial__startswith=prefix,
            serial__regex=rf"^{prefix}\d{{3}}$",  # Ensure exact format match
        )

        max_number = 0
        for shed in existing_sheds:
            try:
                # Get the number after the prefix (should be 3 digits)
                number_str = shed.serial[prefix_len:]
                number = int(number_str)
                if number > max_number:
                    max_number = number
            except (ValueError, IndexError):
                # Skip serials that don't match the expected format
                continue

        next_number = max_number + 1

        # Format with leading zeros (3 digits)
        return f"{prefix}{next_number:03d}"

    def save(self, *args, **kwargs):
        """
        Override save to auto-generate serial number if not provided.
        Also normalizes serial to uppercase.

        Note:
            If you need to ensure uniqueness in high-concurrency scenarios,
            consider wrapping shed creation in a transaction with retry logic
            to handle potential IntegrityErrors from duplicate serials.
        """
        previous_serial = None
        if self.pk:
            previous_serial = (
                Shed.objects.filter(pk=self.pk).values_list("serial", flat=True).first()
            )

        # Only auto-generate if serial is empty or only whitespace
        if not self.serial or not self.serial.strip():
            self.serial = self.generate_next_serial()
        else:
            # Normalize serial to uppercase
            self.serial = self.serial.strip().upper()

        if self.customer_code is not None:
            normalized_customer_code = self.customer_code.strip().upper()
            self.customer_code = normalized_customer_code or None

        super().save(*args, **kwargs)

        from inventory.services.duplicate_serials import (
            sync_duplicate_serial_notifications,
        )

        sync_duplicate_serial_notifications(self, previous_serial=previous_serial)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.serial}"

    def get_style_display(self) -> str:
        style_display = self._get_FIELD_display(self._meta.get_field("style"))
        return f"Deluxe {style_display}" if self.NED else style_display

    def display_abbreviation(self) -> str:
        _styles = {
            "M": "M",
            "CC": "CC",
            "AFram": "AF",
            "Class": "C",
            "Prov": "P",
            "Quak": "Q",
            "DBarn": "DHB",
            "DBGar": "DHBG",
            "MBarn": "MB",
            "AGar": "AFG",
            "CGar": "CCG",
            "DWGar": "DWG",
            "ClassGar": "CG",
            "stu": "S",
        }
        return _styles.get(self.style, self.style)

    def invoice_code(self) -> str:
        """
        Generate invoice-style shed code.
        Format: S + (P|V) + StyleAbbr + Width + Length
        Examples: SPAF1012 (Shed, Painted, A-Frame, 10x12)
                  SVDHB1220 (Shed, Vinyl, Dutch Barn, 12x20)
        """
        # S = Shed
        prefix = "S"
        # P = Painted, V = Vinyl
        siding_type = "P" if self.siding_painted else "V"
        # Style abbreviation
        style_abbr = self.display_abbreviation()
        # Dimensions (width + length, no 'x')
        dimensions = f"{self.width}{self.length}"

        return f"{prefix}{siding_type}{style_abbr}{dimensions}"

    def planning_code(self) -> str:
        """Return compact style+dimension code for load-planning displays."""
        ned_segment = "NED" if self.NED else ""
        # Use kit dimensions for planning when available, to match planner/load UI.
        if self.is_kit and self.kit_width and self.kit_length:
            width, length = self.kit_width, self.kit_length
        else:
            width, length = self.width, self.length
        return (
            f"S{'P' if self.siding_painted else 'V'}"
            f"{ned_segment}{self.display_abbreviation()}{width}{length}"
        )

    # -------------------------------------------------------------------------
    # Hooks
    # -------------------------------------------------------------------------

    @hook(AFTER_UPDATE, when="status", has_changed=True)
    def _log_status_change(self) -> None:
        """
        Record every status transition in ShedStatusLog.

        Uses AFTER_UPDATE so the log entry is only created once the database
        row has actually been updated (no phantom logs from failed saves).
        initial_value() is safe here: it is not reset until on_commit, so it
        still returns the pre-save status during the AFTER_UPDATE hook.
        """
        status_log = ShedStatusLog.objects.create(
            shed=self,
            changed_by=getattr(self, "_status_changed_by", None),
            old_status=self.initial_value("status"),
            new_status=self.status,
        )
        if self.status == self.Status.SOLD:
            from inventory.services.operational_notifications import sold_shed_event_key

            self._sale_notification_event_key = sold_shed_event_key(self, status_log.pk)

    @hook(AFTER_UPDATE, when="status", was=Status.ORDERED)
    @hook(AFTER_UPDATE, when="status", was=Status.TO_ORDER)
    def _maybe_close_load(self) -> None:
        """
        After a shed stops being on its way, close its load if that was the last one.

        This looks only at where every shed on the load stands now, so the order they
        were received in cannot matter. A load that is already received is left alone.
        """
        load_id = self.load_id
        if not load_id and self.contained_in_shed_id:
            load_id = (
                Shed.objects.filter(pk=self.contained_in_shed_id)
                .values_list("load_id", flat=True)
                .first()
            )
        if not load_id:
            return
        load = TruckLoad.objects.filter(pk=load_id, received_date__isnull=True).first()
        if load and load.sheds_have_arrived():
            load.mark_received()


class DesignerCreation(models.Model):
    """A versioned, editable working copy and its idempotent creation receipt."""

    user = models.ForeignKey(User, on_delete=models.PROTECT)
    request_id = models.UUIDField()
    digest = models.CharField(max_length=64)
    inventory_signature = models.CharField(max_length=64, blank=True)
    version = models.PositiveSmallIntegerField(default=1)
    configuration = models.JSONField()
    shed = models.OneToOneField(
        Shed, on_delete=models.CASCADE, related_name="designer_creation", null=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "request_id"], name="designer_create_user_request"
            )
        ]


class ShedHeightProfile(models.Model):
    """
    Configurable base height used by load-planning validation.
    Optional width-specific records can override a style default.
    """

    style = models.CharField(
        max_length=10,
        choices=Shed.Style.choices,
        db_index=True,
        help_text="Shed style this base-height profile applies to.",
    )
    width = models.CharField(
        max_length=5,
        choices=Shed.Width.choices,
        blank=True,
        null=True,
        db_index=True,
        help_text="Optional shed width override for this style.",
    )
    base_height_ft = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        help_text="Base shed height in feet (before selected options).",
    )

    class Meta:
        ordering = ["style", "width"]
        constraints = [
            models.UniqueConstraint(
                fields=["style", "width"],
                name="uniq_shed_height_profile_style_width",
            ),
            models.UniqueConstraint(
                fields=["style"],
                condition=Q(width__isnull=True),
                name="uniq_shed_height_profile_style_default",
            ),
        ]
        verbose_name = "Shed Height Profile"
        verbose_name_plural = "Shed Height Profiles"

    def __str__(self) -> str:
        width_label = f", {self.width}' wide" if self.width else ", default width"
        return f"{self.get_style_display()}{width_label} ({self.base_height_ft} ft)"


class ShadeStructure(models.Model):
    """
    Shade structures are similar to sheds but with fewer attributes.
    They don't use the Options system or many of the shed-specific fields.
    """

    # === Choices as enums ====================================================
    class StructureStyle(models.TextChoices):
        PAVILION = "PAV", _("Pavilion")
        PERGOLA = "PERG", _("Pergola")
        GAZEBO = "GAZ", _("Gazebo")
        CUSTOM = "CUST", _("Custom")

    class Shape(models.TextChoices):
        DODECAGON = "DODEC", _("Dodecagon")
        OCTAGON = "OCT", _("Octagon")
        OVAL = "OVAL", _("Oval")
        RECTANGLE = "RECT", _("Rectangle")

    # === Fields ==============================================================
    serial = models.CharField(max_length=10, db_index=True, blank=True)
    customer_code = models.CharField(
        null=True, blank=True, max_length=10, db_index=True
    )
    width = models.CharField(max_length=10, db_index=True)
    length = models.CharField(max_length=10, db_index=True)
    structure_style = models.CharField(
        max_length=10, choices=StructureStyle.choices, db_index=True
    )
    shape = models.CharField(max_length=10, choices=Shape.choices, db_index=True)
    order_date = models.DateField(blank=True, null=True)
    checklist_type = models.CharField(
        max_length=50,
        choices=ChecklistVariant.choices,
        default=ChecklistVariant.ORDERED_SHED,
        db_index=True,
        help_text="Checklist workflow variant for this shade structure.",
    )

    # Kit fields
    kit = models.BooleanField(default=False, help_text="Is this a kit?")
    kit_width = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        help_text="Kit width (if different from structure width)",
    )
    kit_length = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        help_text="Kit length (if different from structure length)",
    )

    # Container relationship - for when a shade structure is shipped inside a shed
    contained_in_shed = models.ForeignKey(
        "Shed",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="contained_shade_structures",
        help_text="The built shed that contains this shade structure during shipping",
    )

    load = models.ForeignKey(
        "TruckLoad",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="shade_structures",
    )

    manufacturer = models.ForeignKey(
        "leadtime.Manufacturer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="shade_structures",
        help_text="Vendor that built this structure. Legacy records default to Country Lane on the logistics map.",
    )

    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="The store this shade structure belongs to.",
    )

    class Meta:
        indexes = [
            models.Index(fields=["serial"]),
            models.Index(fields=["customer_code"]),
            models.Index(fields=["structure_style"]),
            models.Index(fields=["shape"]),
            models.Index(fields=["width", "length"]),
            models.Index(fields=["order_date"]),
        ]

    @classmethod
    def generate_next_serial(cls, year: int = None, store_number: str = "4") -> str:
        """
        Generate the next serial number in the format: CL{YY}{STORE}{NNN}
        Example: CL264001 (CL + year 26 + store 4 + structure 001)

        Args:
            year: The year to use (defaults to current year)
            store_number: The store number (defaults to "4")

        Returns:
            The next available serial number

        Note:
            This method has a potential race condition if multiple structures are created
            concurrently. Consider adding a unique constraint on the serial field
            and implementing retry logic if needed in high-concurrency scenarios.
        """
        if year is None:
            year = timezone.localdate().year

        year_suffix = str(year)[-2:]  # Last 2 digits of year
        prefix = f"CL{year_suffix}{store_number}"
        prefix_len = len(prefix)

        # Find all structures for this year and store with exact format match
        # The regex ensures we only match serials with exactly 3 digits after the prefix
        existing_structures = cls.objects.filter(
            serial__regex=rf"^{prefix}\d{{3}}$",  # Exact format: prefix + 3 digits
        )

        # Find the maximum sequential number
        max_number = 0
        for structure in existing_structures:
            try:
                # Get the number after the prefix (should be 3 digits)
                number_str = structure.serial[prefix_len:]
                number = int(number_str)
                if number > max_number:
                    max_number = number
            except (ValueError, IndexError):
                # Skip serials that don't match the expected format
                continue

        next_number = max_number + 1

        # Format with leading zeros (3 digits)
        return f"{prefix}{next_number:03d}"

    def save(self, *args, **kwargs):
        """
        Override save to auto-generate serial number if not provided.
        Also normalizes serial to uppercase.

        Note:
            If you need to ensure uniqueness in high-concurrency scenarios,
            consider wrapping structure creation in a transaction with retry logic
            to handle potential IntegrityErrors from duplicate serials.
        """
        previous_serial = None
        if self.pk:
            previous_serial = (
                ShadeStructure.objects.filter(pk=self.pk)
                .values_list("serial", flat=True)
                .first()
            )

        # Only auto-generate if serial is empty or only whitespace
        if not self.serial or not self.serial.strip():
            # Use order_date year if available, otherwise current year
            year = (
                self.order_date.year if self.order_date else timezone.localdate().year
            )
            self.serial = self.generate_next_serial(year=year)
        else:
            # Normalize serial to uppercase
            self.serial = self.serial.strip().upper()

        if self.customer_code is not None:
            normalized_customer_code = self.customer_code.strip().upper()
            self.customer_code = normalized_customer_code or None

        super().save(*args, **kwargs)

        from inventory.services.duplicate_serials import (
            sync_duplicate_serial_notifications,
        )

        sync_duplicate_serial_notifications(self, previous_serial=previous_serial)

    def __str__(self) -> str:
        kit_suffix = " (Kit)" if self.kit else ""
        return f"{self.serial} - {self.get_structure_style_display()} {self.width}x{self.length}{kit_suffix}"


class ExtraLoadItemQuerySet(models.QuerySet):
    def outstanding(self):
        return self.filter(received_at__isnull=True, cancelled=False).exclude(
            received_quantity__gt=0
        )


class ExtraLoadItem(models.Model):
    """General-purpose cargo item that can ship on a load or inside one/more sheds."""

    objects = ExtraLoadItemQuerySet.as_manager()
    po_number = models.CharField(max_length=50, blank=True, db_index=True)
    imported_text = models.TextField(blank=True, editable=False)
    received_at = models.DateTimeField(null=True, blank=True, editable=False)
    received_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, editable=False
    )
    cancelled = models.BooleanField(default=False, editable=False)
    revision = models.PositiveIntegerField(default=0, editable=False)

    class Category(models.TextChoices):
        FURNITURE = "furniture", _("Furniture")
        SHADE_COMPONENT = "shade_component", _("Shade Component")
        MISC = "misc", _("Misc")

    name = models.CharField(max_length=120)
    category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.FURNITURE,
        db_index=True,
    )
    checklist_type = models.CharField(
        max_length=50,
        choices=ChecklistVariant.choices,
        default=ChecklistVariant.ORDERED_SHED,
        db_index=True,
        help_text="Checklist workflow variant for this extra load item.",
    )
    serial = models.CharField(max_length=30, blank=True, db_index=True)
    customer_code = models.CharField(max_length=30, blank=True, db_index=True)
    width = models.CharField(max_length=10, db_index=True, blank=True)
    length = models.CharField(max_length=10, db_index=True, blank=True)
    notes = models.TextField(blank=True, null=True)
    received_quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=(
            "Quantity reported as received on the PO. Received items are not "
            "eligible for future load planning."
        ),
    )
    load = models.ForeignKey(
        "TruckLoad",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="extra_load_items",
    )
    manufacturer = models.ForeignKey(
        "leadtime.Manufacturer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="extra_load_items",
        help_text="Primary vendor for this item. PO line vendors remain available for mixed-vendor loads.",
    )
    contained_in_sheds = models.ManyToManyField(
        "Shed",
        blank=True,
        related_name="contained_extra_items",
        help_text="Sheds that contain all/part of this load item during shipping",
    )
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="The store this extra load item belongs to.",
    )

    @property
    def on_deck(self) -> bool:
        return self.outstanding and self.contained_in_sheds.count() == 0

    @property
    def outstanding(self):
        return not self.cancelled and not self.is_received

    @property
    def is_received(self) -> bool:
        return self.received_at is not None or bool(
            self.received_quantity is not None and self.received_quantity > Decimal("0")
        )

    def save(self, *args, **kwargs):
        if self.customer_code:
            self.customer_code = self.customer_code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.serial or self.name


class ExtraLoadItemActivity(models.Model):
    item = models.ForeignKey(
        ExtraLoadItem, on_delete=models.PROTECT, related_name="activity"
    )
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=32)
    source = models.CharField(max_length=32)
    reason = models.CharField(max_length=240, blank=True)
    previous_load = models.ForeignKey(
        TruckLoad, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    new_load = models.ForeignKey(
        TruckLoad, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    changes = models.JSONField(default=dict)

    class Meta:
        ordering = ["-timestamp", "-pk"]


class POLineItem(models.Model):
    """Parsed line item from an extra load item's PO notes."""

    extra_load_item = models.ForeignKey(
        "ExtraLoadItem",
        on_delete=models.CASCADE,
        related_name="po_line_items",
    )
    sku = models.CharField(max_length=100, db_index=True)
    quantity = models.PositiveIntegerField()
    vendor = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    eta_date = models.DateField(null=True, blank=True)
    order_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["extra_load_item_id", "id"]

    def __str__(self) -> str:
        return f"{self.sku} x{self.quantity}"


class PalletEstimate(models.Model):
    """Probabilistic pallet count estimate for an extra load item."""

    extra_load_item = models.OneToOneField(
        "ExtraLoadItem",
        on_delete=models.CASCADE,
        related_name="pallet_estimate",
    )
    center_estimate = models.PositiveIntegerField()
    low_bound = models.PositiveIntegerField()
    high_bound = models.PositiveIntegerField()
    outlier_min = models.PositiveIntegerField()
    outlier_max = models.PositiveIntegerField()
    simulation_data = models.JSONField(default=list)
    pallets_received = models.PositiveIntegerField(null=True, blank=True)
    confidence = models.PositiveSmallIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def variance(self):
        if self.pallets_received is None:
            return None
        return self.pallets_received - self.center_estimate

    def __str__(self) -> str:
        if self.pallets_received is not None:
            return f"{self.center_estimate} (received {self.pallets_received})"
        return f"{self.center_estimate} ({self.low_bound}-{self.high_bound})"


class ShedShipmentPart(models.Model):
    """Shippable part of a shed so one shed can move on multiple loads."""

    shed = models.ForeignKey(
        "Shed",
        on_delete=models.CASCADE,
        related_name="shipment_parts",
    )
    part_name = models.CharField(max_length=50, blank=True)
    width = models.CharField(max_length=10, db_index=True)
    length = models.CharField(max_length=10, db_index=True)
    load = models.ForeignKey(
        "TruckLoad",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="shed_shipment_parts",
    )
    contained_in_sheds = models.ManyToManyField(
        "Shed",
        blank=True,
        related_name="contained_shed_parts",
        help_text="Sheds that contain this part during shipping",
    )

    @property
    def serial(self) -> str:
        suffix = f"-{self.part_name}" if self.part_name else ""
        return f"{self.shed.serial}{suffix}"

    @property
    def on_deck(self) -> bool:
        return self.contained_in_sheds.count() == 0

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.serial


class ChecklistTemplate(models.Model):
    class TargetType(models.TextChoices):
        SHED = "shed", _("Shed")
        SHADE_STRUCTURE = "shade_structure", _("Shade Structure")
        EXTRA_LOAD_ITEM = "extra_load_item", _("Extra Load Item")

    name = models.CharField(max_length=120)
    target_type = models.CharField(
        max_length=32, choices=TargetType.choices, db_index=True
    )
    category_key = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Category/style key. Example: Shed style value or extra item category value.",
    )
    checklist_type = models.CharField(
        max_length=50,
        choices=ChecklistVariant.choices,
        default=ChecklistVariant.ORDERED_SHED,
        db_index=True,
        help_text="Checklist workflow variant key (e.g. default, premium, warranty).",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["target_type", "category_key", "checklist_type"],
                condition=models.Q(is_active=True),
                name="uniq_active_checklist_template_per_category",
            )
        ]
        ordering = ["target_type", "category_key", "checklist_type", "name"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.get_target_type_display()} · {self.category_key} · {self.checklist_type}"


class ChecklistTemplateItem(models.Model):
    template = models.ForeignKey(
        ChecklistTemplate,
        related_name="items",
        on_delete=models.CASCADE,
    )
    label = models.CharField(max_length=200)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.label


class ChecklistItemState(models.Model):
    template_item = models.ForeignKey(
        ChecklistTemplateItem,
        related_name="states",
        on_delete=models.CASCADE,
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(blank=True, null=True)
    completed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        unique_together = [("template_item", "content_type", "object_id")]
        indexes = [
            models.Index(fields=["content_type", "object_id"]),
            models.Index(fields=["is_completed"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.template_item} [{self.object_id}]"


class ChecklistTemplateAssignment(models.Model):
    template = models.ForeignKey(
        ChecklistTemplate,
        related_name="assignments",
        on_delete=models.CASCADE,
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("template", "content_type", "object_id")]
        indexes = [
            models.Index(fields=["content_type", "object_id"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.template} -> {self.content_type}:{self.object_id}"


class ShedStatusLog(models.Model):
    shed = models.ForeignKey(Shed, on_delete=models.CASCADE)
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    old_status = models.CharField(max_length=10, choices=Shed.Status.choices)
    new_status = models.CharField(max_length=10, choices=Shed.Status.choices)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return (
            f"{self.shed} changed from {self.old_status} to {self.new_status} "
            f"by {self.changed_by} on {self.timestamp}"
        )


class NotificationDelivery(models.Model):
    """Per-channel delivery state for an operational notification event."""

    class EventType(models.TextChoices):
        SHED_SOLD = "shed_sold", _("Shed sold")
        LOAD_RECEIVED = "load_received", _("Load received")
        SET_TAG_SOLD = "set_tag_sold", _("Set Tag / Set Invoice sold")
        LOAD_ORDERED = "load_ordered", _("Load ordered")
        LOAD_ORDER = "load_order", _("Order sent to shed manufacturer")
        LOADING_BRIEF = "loading_brief", _("Loading Brief for a driver")

    class Channel(models.TextChoices):
        EMAIL = "email", _("Email")
        NTFY = "ntfy", _("ntfy")

    class Status(models.TextChoices):
        PREPARED = "prepared", _("Prepared")
        SENDING = "sending", _("Sending")
        SENT = "sent", _("Sent")
        FAILED = "failed", _("Failed")
        SKIPPED = "skipped", _("Skipped")
        # The connection dropped after sending began. Never retried on its own.
        UNCERTAIN = "uncertain", _("Outcome unknown")

    event_key = models.CharField(max_length=160)
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    channel = models.CharField(max_length=16, choices=Channel.choices)
    rule_key = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Notification rule that sent this. Blank for channels without rules.",
    )
    status = models.CharField(max_length=16, choices=Status.choices)
    target = models.CharField(max_length=255, blank=True)
    recipients = models.JSONField(
        default=list,
        blank=True,
        help_text="Addresses resolved for this delivery. Later list edits do not change it.",
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notification_deliveries",
        help_text="Person whose action caused this delivery.",
    )
    priority = models.CharField(max_length=16, blank=True)
    error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event_key", "channel", "rule_key"],
                name="uniq_notification_delivery_event_channel_rule",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.event_type} via {self.channel}: {self.status}"


class OperationalEmailAttempt(models.Model):
    """Persistent audit log for operational SMTP send attempts."""

    class Status(models.TextChoices):
        SENT = "sent", _("Sent")
        FAILED = "failed", _("Failed")

    attempted_at = models.DateTimeField(auto_now_add=True)
    log_label = models.CharField(max_length=120)
    status = models.CharField(max_length=16, choices=Status.choices)
    subject = models.CharField(max_length=255)
    from_email = models.EmailField(blank=True)
    recipient = models.CharField(max_length=500, blank=True)
    smtp_username = models.EmailField(blank=True)
    sent_count = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=500, blank=True)
    error_type = models.CharField(max_length=120, blank=True)
    smtp_code = models.CharField(max_length=20, blank=True)
    smtp_error = models.CharField(max_length=500, blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-attempted_at"]
        indexes = [
            models.Index(fields=["status", "attempted_at"]),
            models.Index(fields=["log_label", "attempted_at"]),
            models.Index(fields=["recipient", "attempted_at"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.log_label} to {self.recipient}: {self.status}"


class SoldShedEmailRecipient(models.Model):
    """Superseded by the "sold-shed" ``notifications.RecipientList`` (issue #590).

    Its addresses were copied there by notifications migration 0003. The table is
    kept, unread, so a rollback still finds the original recipients.
    """

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["email"]
        verbose_name = "Sold Shed Email Recipient"
        verbose_name_plural = "Sold Shed Email Recipients"

    def __str__(self) -> str:  # pragma: no cover - trivial
        if self.name:
            return f"{self.name} <{self.email}>"
        return self.email


class POShippingShedLink(models.Model):
    """Reviewed link from a PO shipping PDF row to a CrossCut shed."""

    shed = models.OneToOneField(
        Shed,
        on_delete=models.CASCADE,
        related_name="po_shipping_link",
    )
    po_number = models.CharField(max_length=30)
    normalized_po_number = models.CharField(max_length=30, db_index=True)
    shipping_date = models.DateField(null=True, blank=True)
    received_quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=(
            "Quantity reported as received on the PO. A linked shed with a "
            "received quantity is not eligible for future load planning."
        ),
    )
    source_text = models.TextField(blank=True)
    parsed_lines = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["normalized_po_number"],
                name="uniq_po_shipping_shed_link_po",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.po_number:
            self.po_number = self.po_number.strip().upper()
        if self.normalized_po_number:
            self.normalized_po_number = self.normalized_po_number.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.po_number} -> {self.shed}"


class ShedOption(models.Model):
    """
    Global catalog of shed options. Reused across many sheds.
    """

    name = models.CharField(
        max_length=120, help_text="Display name (e.g., 'Ridge Vent')."
    )
    code = models.CharField(
        "EBMS product code",
        max_length=64,
        blank=True,
        null=True,
        db_index=True,
        help_text=(
            "Optional EBMS product code for this option. Keep this matched to "
            "the product code used in EBMS."
        ),
    )
    designer_mapping = models.CharField(
        max_length=64,
        blank=True,
        default="",
        choices=designer_mapping_choices,
        help_text=(
            "Verified EBMS codes take precedence. Choose a feature for "
            "a product without a recognized code, or mark it not a Designer feature."
        ),
    )
    default_note = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Optional default note that pre-fills when this option is selected on a shed.",
    )
    buildsheet_element_key = models.CharField(
        max_length=120,
        blank=True,
        default="",
        db_index=True,
        help_text=(
            "Optional buildsheet layout element to mark when this option is "
            "selected. Use the element name from the buildsheet layout editor."
        ),
    )
    # --- Floorplan fields ---
    is_locatable = models.BooleanField(
        default=False,
        db_index=True,
        help_text=(
            "When checked, every shed that includes this option must have it "
            "placed on the floorplan editor. Unplaced locatable options generate "
            "a non-blocking warning notification."
        ),
    )
    floorplan_width_ft = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Feature width along the wall, in feet (used on the floorplan editor).",
    )
    floorplan_depth_ft = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Feature depth away from the wall, in feet (used on the floorplan editor).",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            # Case-insensitive uniqueness for name across all DBs (SQLite, Postgres, etc.)
            models.UniqueConstraint(Lower("name"), name="shedoption_name_ci_unique"),
        ]

    def save(self, *args, **kwargs):
        if self.name:
            self.name = _proper_case(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class ShedOptionAssignment(models.Model):
    """
    Per-shed attachment with per-item metadata.
    One (shed, option) pair is unique.
    """

    WindowGridColor = WindowGridColor

    shed = models.ForeignKey(
        "inventory.Shed", on_delete=models.CASCADE, related_name="option_links"
    )
    option = models.ForeignKey(
        ShedOption, on_delete=models.PROTECT, related_name="assignments"
    )
    quantity = models.PositiveIntegerField(default=1)
    color = models.CharField(
        max_length=10,
        choices=Shed.Color.choices,
        blank=True,
        default="",
        help_text="Color for color-specific options such as Window Box.",
    )
    window_grid_color = models.CharField(
        max_length=10,
        choices=WindowGridColor.choices,
        blank=True,
        default="",
        verbose_name="Grid color",
    )
    note = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        unique_together = [("shed", "option")]
        verbose_name = "Shed Option (assigned)"
        verbose_name_plural = "Shed Options (assigned)"

        indexes = [
            models.Index(fields=["option", "shed"]),
        ]

    def __str__(self) -> str:
        return f"{self.shed} · {self.option} ×{self.quantity}"


class BuildsheetLayout(models.Model):
    """
    A named set of element positions for the buildsheet PDF overlay.

    ``layout_data`` stores a mapping of element name → element descriptor dict:
      {
        "NED": {
          "type": "circle",   # "circle" | "box" | "text"
          "x": 240,
          "y": 2000,
          "w": 400,
          "h": 125,
          "text": ""          # display text (used for "text" elements)
        },
        ...
      }

    Legacy format (list [x, y, w, h]) is accepted and normalised on read.
    All coordinates are in the original 2478×3228 coordinate space used by
    buildsheet_tool.py.
    """

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    is_default = models.BooleanField(
        default=False,
        help_text="Mark as a default template available for quick-start.",
    )
    layout_data = models.JSONField(
        default=dict,
        help_text=(
            "Element descriptors: "
            "{element_name: {type, x, y, w, h, text}}. "
            "Legacy list format [x, y, w, h] is also accepted."
        ),
    )
    background_image = models.ImageField(
        upload_to="buildsheet_backgrounds/",
        blank=True,
        null=True,
        help_text=(
            "Optional custom background image for this layout. "
            "Leave blank to use the default buildsheet image."
        ),
    )
    background_pdf = models.FileField(
        upload_to="buildsheet_backgrounds/",
        blank=True,
        null=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text=(
            "Optional PDF buildsheet template. When set, generated buildsheets "
            "use the first page as the background."
        ),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="buildsheet_layouts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "name"]

    def __str__(self) -> str:
        return self.name


class BuildsheetLayoutAuditLog(models.Model):
    """
    Immutable audit record for every create, update, or delete of a
    :class:`BuildsheetLayout`.
    """

    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"

    layout = models.ForeignKey(
        BuildsheetLayout,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        help_text="Null when the layout has been deleted.",
    )
    layout_name = models.CharField(
        max_length=100,
        help_text="Snapshot of the layout name; preserved after deletion.",
    )
    changed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=10, choices=Action.choices)
    previous_data = models.JSONField(default=dict)
    new_data = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return (
            f"{self.action} '{self.layout_name}' by {self.changed_by}"
            f" at {self.timestamp}"
        )


class FloorplanPlacement(models.Model):
    """
    Per-shed placement of a locatable option on the floorplan canvas.

    Coordinate system (stored in feet):
    - Origin (0, 0): front-left interior corner of the shed.
    - X axis: left → right, range 0 … shed.width.
    - Y axis: front → back, range 0 … shed.length.
    - pos_x / pos_y represent the *center* of the feature's bounding box.
    - Wall features store the canonical wall edge value for pos_x or pos_y:
        front  → pos_y = 0
        back   → pos_y = shed.length
        left   → pos_x = 0
        right  → pos_x = shed.width
    """

    class Wall(models.TextChoices):
        FRONT = "front", "Front"
        BACK = "back", "Back"
        LEFT = "left", "Left"
        RIGHT = "right", "Right"
        INTERIOR = "interior", "Interior"

    shed = models.ForeignKey(
        Shed,
        on_delete=models.CASCADE,
        related_name="floorplan_placements",
    )
    option_assignment = models.ForeignKey(
        ShedOptionAssignment,
        on_delete=models.CASCADE,
        related_name="floorplan_placements",
    )
    placement_index = models.PositiveIntegerField(
        default=1,
        help_text="1-based index when an option has quantity > 1.",
    )
    pos_x = models.FloatField(
        help_text="Center X in feet from the left wall.",
    )
    pos_y = models.FloatField(
        help_text="Center Y in feet from the front wall.",
    )
    wall = models.CharField(
        max_length=10,
        choices=Wall.choices,
        blank=True,
        default="",
        help_text="Wall this feature is attached to; blank for freestanding interior.",
    )
    placed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    placed_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["shed", "option_assignment", "placement_index"]
        unique_together = [("option_assignment", "placement_index")]
        indexes = [
            models.Index(fields=["shed"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return (
            f"{self.shed.serial} · {self.option_assignment.option.name}"
            f" #{self.placement_index} @ ({self.pos_x:.1f}, {self.pos_y:.1f}) ft"
        )


from .order_packet_models import OrderGap, OrderNote, ShedSheet  # noqa: E402,F401
from .order_release_models import LoadRelease  # noqa: E402,F401
from .order_verification_models import OrderVerification  # noqa: E402,F401
