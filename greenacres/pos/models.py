from django.db import models


DELIVERY_PRICE_COLUMNS = [
    ("Furniture - No Setup", "furniture_no_setup"),
    ("Furniture - w/ Setup", "furniture_with_setup"),
    ("6-8 Wide Delivery", "wide_6_8"),
    ("10-12 Wide Delivery", "wide_10_12"),
    ("14 Wide Delivery", "wide_14"),
    ("BOS", "bos"),
    ("Gazebo Delivery", "gazebo"),
    ("Pavilion Delivery", "pavilion"),
    ("Double Delivery", "double_delivery"),
    ("Playset Delivery with Setup", "playset_with_setup"),
    ("Mule Delivery", "mule_delivery"),
]


class DeliveryPriceGroup(models.Model):
    """One reusable, complete delivery-price matrix shared by many ZIPs."""

    name = models.CharField(max_length=100, unique=True)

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
        ordering = ["name"]
        verbose_name = "Delivery price group"
        verbose_name_plural = "Delivery price groups"

    def __str__(self):
        return self.name

    CSV_COLUMN_MAP = [("ZIP", None), *DELIVERY_PRICE_COLUMNS]

    @classmethod
    def price_fields(cls):
        """Return list of (verbose_name, field_name) for all price fields."""
        return DELIVERY_PRICE_COLUMNS.copy()


class ZipDeliveryRate(models.Model):
    """One authoritative ZIP list, with each ZIP assigned to a price group."""

    zip_code = models.CharField(max_length=10, unique=True, db_index=True)
    delivery_price_group = models.ForeignKey(
        DeliveryPriceGroup,
        on_delete=models.PROTECT,
        related_name="zip_delivery_rates",
        verbose_name="delivery price group",
    )

    class Meta:
        ordering = ["zip_code"]
        verbose_name = "Delivery ZIP"
        verbose_name_plural = "Delivery ZIPs"

    def __str__(self):
        return self.zip_code

    @classmethod
    def price_fields(cls):
        """Compatibility helper for callers that display the delivery matrix."""
        return DeliveryPriceGroup.price_fields()
