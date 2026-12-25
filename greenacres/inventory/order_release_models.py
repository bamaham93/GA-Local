"""The packet of buildsheets released for a load (#686).

A release is a record of what was decided at that moment, not a lock. It sends nothing,
and the load and its sheds stay editable. A later change needs a new release.
"""

from django.conf import settings
from django.db import models


class LoadRelease(models.Model):
    """Never edited, except to record that this release was ordered."""

    load = models.ForeignKey(
        "inventory.TruckLoad", on_delete=models.CASCADE, related_name="releases"
    )
    number = models.PositiveIntegerField()
    # 0 for a first order. Counts up only when it replaces one already ordered.
    revision = models.PositiveIntegerField(default=0)
    order_date = models.DateField(help_text="Printed on the buildsheets.")
    contents = models.JSONField()
    fingerprint = models.CharField(max_length=64)
    removed = models.JSONField(default=list, help_text="Serials no longer on the load.")
    problems = models.JSONField(default=list)
    reason = models.CharField(max_length=500, blank=True)
    shop_note = models.CharField(max_length=1000, blank=True)
    file_name = models.CharField(max_length=80)
    sha256 = models.CharField(max_length=64)
    pages = models.PositiveIntegerField()
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    released_at = models.DateTimeField(auto_now_add=True)
    ordered_at = models.DateTimeField(null=True, blank=True)
    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(
                fields=["load", "number"], name="load_release_number_unique"
            )
        ]

    def __str__(self):
        return f"{self.load} release {self.number}"
