from django.db import models


class ZipDeliveryRate(models.Model):
    """Delivery pricing by ZIP code, imported from the pricing spreadsheet."""

    zip_code = models.CharField(max_length=10, unique=True, db_index=True)

    # Price columns — null means "N/A" for that delivery type
    furniture_no_setup = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Furniture - No Setup",
    )
    furniture_with_setup = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Furniture - w/ Setup",
    )
    wide_6_8 = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="6-8 Wide Delivery",
    )
    wide_10_12 = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="10-12 Wide Delivery",
    )
    wide_14 = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="14 Wide Delivery",
    )
    bos = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="BOS",
    )
    gazebo = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Gazebo Delivery",
    )
    pavilion = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Pavilion Delivery",
    )
    double_delivery = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Double Delivery",
    )
    playset_with_setup = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Playset Delivery with Setup",
    )
    mule_delivery = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True,
        verbose_name="Mule Delivery",
    )

    class Meta:
        ordering = ["zip_code"]
        verbose_name = "ZIP Delivery Rate"
        verbose_name_plural = "ZIP Delivery Rates"

    def __str__(self):
        return self.zip_code

    # Ordered mapping used by both the admin importer and the lookup view
    CSV_COLUMN_MAP = [
        ("ZIP", None),  # handled separately as zip_code
        ("Furniture - No Setup", "furniture_no_setup"),
        ("Furniture - w/ Setup", "furniture_with_setup"),
        ("6-8 Wide Delivery", "wide_6_8"),
        ("10-12 Wide Delivery", "wide_10_12"),
        ("14 Wide Delivery", "wide_14"),
        ("BOS", "bos"),
        ("Gazebo Delivery", "gazebo"),
        ("Pavillion Delivery", "pavilion"),
        ("Double Delivery", "double_delivery"),
        ("Playset Delivery with Setup", "playset_with_setup"),
        ("Mule Delivery", "mule_delivery"),
    ]

    @classmethod
    def price_fields(cls):
        """Return list of (verbose_name, field_name) for all price fields."""
        return [(label, field) for label, field in cls.CSV_COLUMN_MAP if field is not None]
