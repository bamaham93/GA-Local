from decimal import Decimal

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

    # Price columns - null means "N/A" for that delivery type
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

    # Absent keys inherit the corresponding group rate. Zero is a real price.
    delivery_overrides_cents = models.JSONField(default=dict, blank=True, editable=False)

    def delivery_price(self, field):
        if field in self.delivery_overrides_cents:
            return Decimal(self.delivery_overrides_cents[field]).scaleb(-2)
        return getattr(self.delivery_price_group, field)

    zip_code = models.CharField(max_length=10, unique=True, db_index=True)
    delivery_price_group = models.ForeignKey(
        DeliveryPriceGroup,
        on_delete=models.PROTECT,
        related_name="zip_delivery_rates",
        verbose_name="delivery price group",
    )
    site_prep_price_group = models.ForeignKey(
        DeliveryPriceGroup,
        on_delete=models.PROTECT,
        related_name="site_prep_zip_delivery_rates",
        verbose_name="site-prep ZIP zone",
        help_text="Site-prep zone, managed independently from delivery pricing.",
    )

    class Meta:
        ordering = ["zip_code"]
        verbose_name = "Delivery ZIP"
        verbose_name_plural = "Delivery ZIPs"

    def __str__(self):
        return self.zip_code

    def save(self, *args, **kwargs):
        if not self.site_prep_price_group_id:
            self.site_prep_price_group = self.delivery_price_group
        super().save(*args, **kwargs)

    @classmethod
    def price_fields(cls):
        """Compatibility helper for callers that display the delivery matrix."""
        return DeliveryPriceGroup.price_fields()


class SitePrepType(models.Model):
    """Reusable pricing inputs for one type of site preparation."""

    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    base_price = models.DecimalField(max_digits=8, decimal_places=2)
    price_per_square_foot = models.DecimalField(max_digits=8, decimal_places=2)
    material_depth_inches = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default="6.00",
        help_text="Depth used only for the internal material-cost estimate.",
    )
    material_price_per_ton = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default="30.00",
        help_text="Price per ton used only for the internal material-cost estimate.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Site prep type"
        verbose_name_plural = "Site prep types"

    def __str__(self):
        return self.name


class ZipSitePrepSurcharge(models.Model):
    """ZIP-specific site-prep surcharge that takes precedence over its zone."""

    zip_delivery_rate = models.ForeignKey(
        ZipDeliveryRate,
        on_delete=models.CASCADE,
        related_name="site_prep_surcharges",
    )
    site_prep_type = models.ForeignKey(
        SitePrepType,
        on_delete=models.CASCADE,
        related_name="zip_surcharges",
    )
    surcharge = models.DecimalField(max_digits=8, decimal_places=2, default="0.00")
    is_override = models.BooleanField(
        default=True,
        help_text="When selected, this ZIP amount supersedes its site-prep zone.",
    )

    class Meta:
        ordering = ["zip_delivery_rate__zip_code", "site_prep_type__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["zip_delivery_rate", "site_prep_type"],
                name="unique_site_prep_surcharge_per_zip_and_type",
            )
        ]
        verbose_name = "ZIP site-prep surcharge"
        verbose_name_plural = "ZIP site-prep surcharges"

    def __str__(self):
        return f"{self.zip_delivery_rate.zip_code} - {self.site_prep_type.name}"


class DeliveryGroupSitePrepSurcharge(models.Model):
    """Default site-prep surcharge shared by ZIPs in one site-prep zone."""

    delivery_price_group = models.ForeignKey(
        DeliveryPriceGroup,
        on_delete=models.CASCADE,
        related_name="site_prep_surcharges",
        verbose_name="site-prep ZIP zone",
    )
    site_prep_type = models.ForeignKey(
        SitePrepType,
        on_delete=models.CASCADE,
        related_name="zone_surcharges",
    )
    surcharge = models.DecimalField(max_digits=8, decimal_places=2, default="0.00")

    class Meta:
        ordering = ["delivery_price_group__name", "site_prep_type__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["delivery_price_group", "site_prep_type"],
                name="unique_site_prep_surcharge_per_zone_and_type",
            )
        ]
        verbose_name = "Site-prep zone surcharge"
        verbose_name_plural = "Site-prep zone surcharges"

    def __str__(self):
        return f"{self.delivery_price_group.name} - {self.site_prep_type.name}"

