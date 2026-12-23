"""Recorded comparisons of a shed's specification with its order (issue #686)."""

from django.conf import settings
from django.db import models
from django.db.models import Q


class OrderVerification(models.Model):
    """What a person compared, the exact specification they saw, and the result.

    Rows are never edited. A newer row replaces an older one, and a changed
    specification makes the newest one out of date.
    """

    class Basis(models.TextChoices):
        INVOICE = "invoice", "Customer invoice"
        STOCK = "stock", "Stock specification"

    class Result(models.TextChoices):
        MATCHES = "matches", "Matches"
        DIFFERS = "differs", "Differences found"

    shed = models.ForeignKey(
        "inventory.Shed", on_delete=models.CASCADE, related_name="order_verifications"
    )
    basis = models.CharField(max_length=10, choices=Basis.choices)
    result = models.CharField(max_length=10, choices=Result.choices)
    invoice_number = models.CharField(max_length=40, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    salesperson = models.CharField(max_length=80, blank=True)
    # One entry per line: key, answer, comment.
    line_results = models.JSONField(default=list)
    missing_from_crosscut = models.TextField(blank=True)
    handwritten_notes = models.TextField(blank=True)
    specification = models.JSONField()
    fingerprint = models.CharField(max_length=64, db_index=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="order_verifications",
    )
    verified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(basis="invoice", invoice_number=""),
                name="order_verification_invoice_number",
            )
        ]

    def __str__(self):
        return f"{self.shed}: {self.get_basis_display()} {self.get_result_display()}"
