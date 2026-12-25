"""Why an order went ahead with an open problem, and sheets drawn by hand (#686)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class OrderGap(models.Model):
    """Something CrossCut could not do. Each use is a note or a sheet that names it."""

    title = models.CharField(max_length=120)
    fixed_at = models.DateTimeField(null=True, blank=True)
    link = models.URLField(blank=True, help_text="Where the fix is being tracked.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(Lower("title"), name="order_gap_title_ci")
        ]

    def __str__(self):
        return self.title


class OrderNote(models.Model):
    """One person's reason for going ahead with one open check.

    It covers the check only while the problem reads the same. Rows are kept.
    """

    class Reason(models.TextChoices):
        GAP = "gap", "CrossCut can't handle this yet"
        CORRECT = "correct", "It's right as it is"
        ELSEWHERE = "elsewhere", "Handled outside CrossCut"

    shed = models.ForeignKey(
        "inventory.Shed",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="order_notes",
    )
    load = models.ForeignKey(
        "inventory.TruckLoad",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="order_notes",
    )
    check_key = models.CharField(max_length=20)
    check_name = models.CharField(max_length=60)
    problem = models.TextField()
    context = models.CharField(max_length=64, blank=True)
    reason = models.CharField(max_length=10, choices=Reason.choices)
    note = models.CharField(max_length=500)
    gap = models.ForeignKey(
        OrderGap,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notes",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(shed__isnull=False, load__isnull=True)
                | Q(shed__isnull=True, load__isnull=False),
                name="order_note_one_subject",
            )
        ]

    def __str__(self):
        return f"{self.shed or self.load}: {self.check_name}"


class ShedSheet(models.Model):
    """A buildsheet someone drew or scanned, kept as a PDF.

    The PDF is in the database, so it needs a login to open and is in every backup.
    """

    class Kind(models.TextChoices):
        REPLACE = "replace", "Use instead of CrossCut's buildsheet"
        EXTRA = "extra", "Add after CrossCut's buildsheet"

    shed = models.ForeignKey(
        "inventory.Shed", on_delete=models.CASCADE, related_name="own_sheets"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    pdf = models.BinaryField()
    pages = models.PositiveSmallIntegerField()
    note = models.CharField(max_length=500, blank=True)
    gap = models.ForeignKey(
        OrderGap,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sheets",
    )
    fingerprint = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"{self.shed}: {self.get_kind_display()}"
