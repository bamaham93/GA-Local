from django.core.validators import RegexValidator
from django.db import models

HEX_COLOR_VALIDATOR = RegexValidator(
    r"^#[0-9A-Fa-f]{6}$", "Enter a hex color like #2563eb."
)


class MapLayer(models.Model):
    name = models.CharField(max_length=150, unique=True)
    description = models.TextField(blank=True)
    color = models.CharField(
        max_length=7,
        default="#2563eb",
        validators=[HEX_COLOR_VALIDATOR],
        help_text="Hex color used to render this layer's features on the map.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Offered as a selectable overlay on the Logistics map.",
    )
    default_visible = models.BooleanField(
        default=True,
        help_text="Checked by default when the map loads.",
    )
    source_filename = models.CharField(max_length=255, blank=True)
    imported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class MapFeature(models.Model):
    layer = models.ForeignKey(MapLayer, on_delete=models.CASCADE, related_name="features")
    label = models.CharField(max_length=255, blank=True)
    geometry = models.JSONField(
        help_text='Raw GeoJSON geometry object, e.g. {"type": "Point", "coordinates": [-84.55, 33.95]}.'
    )
    properties = models.JSONField(
        default=dict,
        blank=True,
        help_text="Arbitrary GeoJSON feature properties, preserved on import/export.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["layer", "label", "id"]

    def __str__(self) -> str:
        return self.label or f"{self.layer.name} feature #{self.pk}"

    @property
    def geometry_type(self) -> str:
        return (self.geometry or {}).get("type", "")
