from django.db import models


class VendorLink(models.Model):
    """A vendor website link shown on the Vendor Links page."""

    name = models.CharField(max_length=200)
    url = models.URLField(max_length=500)
    image_url = models.URLField(
        max_length=500,
        blank=True,
        help_text="External URL for the vendor logo/image.",
    )
    description = models.CharField(max_length=500, blank=True)
    order = models.PositiveSmallIntegerField(
        default=0,
        help_text="Lower numbers appear first.",
    )
    management_only = models.BooleanField(
        default=False,
        help_text="Show this link only to users in the Management group.",
    )
    manufacturer = models.ForeignKey(
        "leadtime.Manufacturer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vendor_links",
        help_text="Link to a manufacturer to enable the 'Lead Times' button on this card.",
    )

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "Vendor Link"
        verbose_name_plural = "Vendor Links"

    def __str__(self):
        return self.name
