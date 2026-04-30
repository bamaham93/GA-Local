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

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "Vendor Link"
        verbose_name_plural = "Vendor Links"

    def __str__(self):
        return self.name
