from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class LotZone(models.Model):
    """A named zone on the lot (e.g. South Roadside, North Fenceline)."""

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Lot Zone"
        verbose_name_plural = "Lot Zones"

    def __str__(self):
        return self.name


class LotMoveTask(models.Model):
    """A request to move a shed from one lot zone to another."""

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        ASSIGNED = "assigned", _("Assigned")
        IN_PROGRESS = "in_progress", _("In Progress")
        COMPLETED = "completed", _("Completed")
        BLOCKED = "blocked", _("Blocked")
        CANCELLED = "cancelled", _("Cancelled")
        NEEDS_REVIEW = "needs_review", _("Needs Review")

    ACTIVE_STATUSES = {Status.OPEN, Status.ASSIGNED, Status.IN_PROGRESS}
    CLOSED_STATUSES = {Status.COMPLETED, Status.BLOCKED, Status.CANCELLED}

    shed = models.ForeignKey(
        "inventory.Shed",
        on_delete=models.CASCADE,
        related_name="lot_move_tasks",
    )

    from_zone = models.ForeignKey(
        LotZone,
        related_name="move_tasks_from",
        on_delete=models.PROTECT,
    )

    to_zone = models.ForeignKey(
        LotZone,
        related_name="move_tasks_to",
        on_delete=models.PROTECT,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    priority = models.PositiveSmallIntegerField(
        default=3,
        help_text="1 = highest priority, 5 = lowest.",
    )

    reason = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    worker_notes = models.TextField(blank=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="requested_lot_moves",
        on_delete=models.PROTECT,
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="assigned_lot_moves",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="completed_lot_moves",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    requested_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    # Future visual map support
    from_x = models.FloatField(null=True, blank=True)
    from_y = models.FloatField(null=True, blank=True)
    to_x = models.FloatField(null=True, blank=True)
    to_y = models.FloatField(null=True, blank=True)
    from_rotation = models.FloatField(null=True, blank=True)
    to_rotation = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["priority", "-requested_at"]
        verbose_name = "Lot Move Task"
        verbose_name_plural = "Lot Move Tasks"

    def __str__(self):
        return (
            f"Move {self.shed.serial}: "
            f"{self.from_zone} → {self.to_zone} [{self.get_status_display()}]"
        )

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES
