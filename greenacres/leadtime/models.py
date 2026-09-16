from django.db import models


class Manufacturer(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10, unique=True)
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

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @classmethod
    def selectable(cls, current_id=None):
        """Return vendors allowed for new work, retaining an existing assignment."""
        queryset = cls.objects.filter(active=True)
        if current_id:
            queryset = cls.objects.filter(models.Q(active=True) | models.Q(pk=current_id))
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
