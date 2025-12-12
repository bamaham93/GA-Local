from datetime import datetime

from django.conf import settings
from django.db import models
from django.utils import timezone


class CalendarEvent(models.Model):
    """
    A dated event shown on the CrossCut calendar.

    Initially used for TruckLoad lifecycle events (pickup / arrival),
    but intentionally generic so it can be extended later.
    """

    class Kind(models.TextChoices):
        LOAD_PICKUP = "LOAD_PICKUP", "Load Pickup"
        LOAD_ARRIVAL = "LOAD_ARRIVAL", "Load Arrival"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        TENTATIVE = "TENTATIVE", "Tentative"
        CONFIRMED = "CONFIRMED", "Confirmed"
        DONE = "DONE", "Done"
        CANCELED = "CANCELED", "Canceled"

    title = models.CharField(
        max_length=200,
        blank=True,
        help_text="Optional display title. If blank, derived from linked object.",
    )

    start_dt = models.DateTimeField(
        help_text="Start datetime (stored as datetime, rendered date-only initially)."
    )

    end_dt = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional end datetime for future timed events.",
    )

    all_day = models.BooleanField(
        default=True,
        help_text="Treat this as an all-day event (date-focused UX).",
    )

    kind = models.CharField(
        max_length=32,
        choices=Kind.choices,
        default=Kind.OTHER,
    )

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )

    # Primary business linkage (v1 focus)
    truckload = models.ForeignKey(
        "inventory.TruckLoad",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="calendar_events",
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_calendar_events",
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_calendar_events",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("start_dt", "id")
        constraints = [
            # Ensures we can safely auto-sync one event per load + kind
            models.UniqueConstraint(
                fields=["truckload", "kind"],
                name="uniq_event_per_truckload_kind",
            )
        ]

    def __str__(self) -> str:
        if self.title:
            return self.title
        if self.truckload:
            return f"{self.get_kind_display()} — {self.truckload}"
        return f"{self.get_kind_display()} @ {self.start_dt.date()}"

    # -------------------------
    # Display helpers
    # -------------------------

    @property
    def display_date(self):
        """
        Local date for calendar rendering (date-only UX).
        """
        return timezone.localtime(self.start_dt).date()

    @property
    def display_title(self) -> str:
        """
        What the calendar should show as the event label.
        """
        if self.title:
            return self.title

        if self.truckload:
            if self.kind == self.Kind.LOAD_PICKUP:
                return f"Load {self.truckload.load_number} Pickup"
            if self.kind == self.Kind.LOAD_ARRIVAL:
                return f"Load {self.truckload.load_number} Arrival"

        return self.get_kind_display()

    # -------------------------
    # Utilities
    # -------------------------

    @staticmethod
    def default_dt_for_date(d):
        """
        Convert a date into a timezone-aware datetime
        without midnight/DST edge cases.
        """
        tz = timezone.get_current_timezone()
        return timezone.make_aware(
            datetime(d.year, d.month, d.day, 9, 0, 0),
            tz,
        )
