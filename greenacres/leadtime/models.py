from django.core.exceptions import ValidationError
from django.db import models


class Manufacturer(models.Model):
    class Category(models.TextChoices):
        FURNITURE = "furniture", "Furniture"
        SHEDS = "sheds", "Sheds"
        SHADE_STRUCTURES = "shade-structures", "Shade Structures"
        MISCELLANEOUS = "misc", "Miscellaneous"

    class OrderIntervalUnit(models.TextChoices):
        DAYS = "days", "Days"
        WEEKS = "weeks", "Weeks"
        MONTHS = "months", "Months"

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10, unique=True)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.FURNITURE,
        help_text="Category used to organize the Lead Times page.",
    )
    description = models.CharField(max_length=255, blank=True)
    street_address = models.CharField(max_length=160, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=2, blank=True)
    postal_code = models.CharField(max_length=10, blank=True)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Approximate latitude used by the Logistics Flow Map.",
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Approximate longitude used by the Logistics Flow Map.",
    )
    active = models.BooleanField(
        default=True,
        help_text=(
            "Clear this when the vendor is no longer used for new work. "
            "Existing records and imports remain available."
        ),
    )
    shipping_days = models.PositiveSmallIntegerField(
        default=0,
        help_text="Calendar days added after production lead time for shipping.",
    )
    next_order_date = models.DateField(
        null=True,
        blank=True,
        help_text=(
            "The next known order date. The lead-time calculator advances this "
            "date by the recurring interval when it has passed."
        ),
    )
    order_interval_amount = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="How often orders are placed after the next order date.",
    )
    order_interval_unit = models.CharField(
        max_length=6,
        choices=OrderIntervalUnit.choices,
        blank=True,
        help_text="Unit for the recurring order interval.",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        next_order_date__isnull=True,
                        order_interval_amount__isnull=True,
                        order_interval_unit="",
                    )
                    | models.Q(
                        next_order_date__isnull=False,
                        order_interval_amount__gt=0,
                        order_interval_unit__in=["days", "weeks", "months"],
                    )
                ),
                name="manufacturer_order_schedule_complete",
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        schedule_values = [
            self.next_order_date is not None,
            self.order_interval_amount is not None,
            bool(self.order_interval_unit),
        ]
        if any(schedule_values) and not all(schedule_values):
            raise ValidationError(
                "Set the next order date, interval amount, and interval unit together, "
                "or leave all three blank."
            )

    @classmethod
    def selectable(cls, current_id=None):
        """Return vendors allowed for new work, retaining an existing assignment."""
        queryset = cls.objects.filter(active=True)
        if current_id:
            queryset = cls.objects.filter(
                models.Q(active=True) | models.Q(pk=current_id)
            )
        return queryset.order_by("name")

    @property
    def logistics_location(self):
        return ", ".join(value for value in [self.city, self.state] if value)

    @property
    def is_map_ready(self):
        return self.latitude is not None and self.longitude is not None


class LeadTime(models.Model):
    time_unit_choices = {
        "days": "Days",
        "wks": "Weeks",
        "months": "Months",
    }
    manufacturer = models.ForeignKey(
        Manufacturer, on_delete=models.PROTECT, related_name="lead_times"
    )
    product_line = models.CharField(max_length=50)
    leadtime_units = models.CharField(max_length=10, choices=time_unit_choices)
    lead_time = models.CharField(max_length=15)

    def __str__(self):
        return f"{self.manufacturer} {self.product_line} Lead Time"
