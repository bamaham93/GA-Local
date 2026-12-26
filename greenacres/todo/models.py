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
        return (
            f"Cash Audit #{self.pk} on {timezone.localtime(self.created_at):%Y-%m-%d}"
        )


class Project(models.Model):
    store = models.ForeignKey("stores.Store", on_delete=models.PROTECT)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "name"], name="todo_project_store_name"
            )
        ]

    def __str__(self):
        return self.name


class Task(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING = "waiting", "Waiting"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.IntegerChoices):
        URGENT = 1, "Urgent"
        HIGH = 2, "High"
        NORMAL = 3, "Normal"
        LOW = 4, "Low"

    store = models.ForeignKey("stores.Store", on_delete=models.PROTECT)
    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.PROTECT, related_name="tasks"
    )
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="subtasks"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    next_action = models.CharField(max_length=300, blank=True)
    waiting_on = models.CharField(max_length=200, blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="work_tasks",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    priority = models.PositiveSmallIntegerField(
        choices=Priority.choices, default=Priority.NORMAL
    )
    due_date = models.DateField(null=True, blank=True)
    follow_up_date = models.DateField(null=True, blank=True)
    customer_id = models.CharField(
        max_length=100,
        blank=True,
        help_text="Customer ID from the source system; no customer data is fetched.",
    )
    # Namespaced identity (e.g. inventory.photo + shed ID), reserved for verified producers.
    source_kind = models.CharField(max_length=100, blank=True, editable=False)
    source_key = models.CharField(max_length=200, blank=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="created_work_tasks",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "due_date", "pk"]
        indexes = [
            models.Index(
                fields=["store", "status", "follow_up_date"], name="todo_store_followup"
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "source_kind", "source_key"],
                condition=~models.Q(source_kind=""),
                name="todo_unique_source",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(source_kind="", source_key="")
                    | (~models.Q(source_kind="") & ~models.Q(source_key=""))
                ),
                name="todo_source_pair",
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        from .work import store_assignees

        errors = {}
        if self.project_id and self.project.store_id != self.store_id:
            errors["project"] = "Choose a project in this store."
        if self.parent_id:
            if self.parent.store_id != self.store_id:
                errors["parent"] = "Choose a parent in this store."
            elif self.parent.parent_id or self.parent_id == self.pk:
                errors["parent"] = "Subtasks may only have a top-level parent."
            elif self.parent.status in [
                self.Status.DONE,
                self.Status.CANCELLED,
            ] and self.status not in [self.Status.DONE, self.Status.CANCELLED]:
                errors["parent"] = "Reopen the parent before adding unresolved work."
            elif self.pk and self.subtasks.exists():
                errors["parent"] = "A task with subtasks cannot become a subtask."
        if (
            self.assignee_id
            and self.store_id
            and not store_assignees(self.store).filter(pk=self.assignee_id).exists()
        ):
            errors["assignee"] = "Choose an active user with access to this store."
        if (
            self.status == self.Status.DONE
            and self.pk
            and self.subtasks.exclude(
                status__in=[self.Status.DONE, self.Status.CANCELLED]
            ).exists()
        ):
            errors["status"] = "Resolve the open subtasks before completing this task."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title


class TaskEvent(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)
    message = models.TextField()

    class Meta:
        ordering = ["-created_at", "-pk"]
