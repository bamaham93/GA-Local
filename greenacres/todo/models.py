from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class CashAudit(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    counts = models.JSONField()
    subtotals = models.JSONField()
    total = models.DecimalField(max_digits=10, decimal_places=2)
    ebms_balance = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    difference = models.DecimalField(max_digits=10, decimal_places=2)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"Cash Audit #{self.pk} on {timezone.localtime(self.created_at):%Y-%m-%d}"
