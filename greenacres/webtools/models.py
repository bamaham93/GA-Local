from django.db import models


class DesignerColorCatalog(models.Model):
    """Shared ordered palette; one row for the shed designer."""

    colors = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)


class SerialAlias(models.Model):
    """
    Maps a photo-embedded (old) serial number to the actual/current serial.
    Use when the website reuses photos from an older shed.
    """

    photo_serial = models.CharField(
        max_length=20,
        unique=True,
        help_text="Serial as seen in the reused photo (old serial).",
    )
    actual_serial = models.CharField(
        max_length=20, help_text="Current/true shed serial for this listing."
    )
    note = models.CharField(max_length=200, blank=True)
    active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Serial Alias"
        verbose_name_plural = "Serial Aliases"

    def __str__(self):
        return f"{self.photo_serial} → {self.actual_serial}"
