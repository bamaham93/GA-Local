import uuid

from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone


class TwentySyncEvent(models.Model):
    """Durable outbound queue for CrossCut changes that should sync to Twenty."""

    class Action(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        DELETED = "deleted", "Deleted"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    source_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.PROTECT,
        related_name="twenty_sync_events",
    )
    source_model = models.CharField(max_length=120, db_index=True)
    source_object_id = models.CharField(max_length=64, db_index=True)
    source_label = models.CharField(max_length=255, blank=True)
    action = models.CharField(max_length=20, choices=Action.choices, db_index=True)
    payload = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [
            models.Index(fields=["status", "next_attempt_at", "created_at"]),
            models.Index(fields=["source_model", "source_object_id", "created_at"]),
        ]

    def __str__(self):
        return (
            f"{self.source_model}:{self.source_object_id} "
            f"{self.action} ({self.status})"
        )

    def mark_sent(self):
        now = timezone.now()
        self.status = self.Status.SENT
        self.sent_at = now
        self.last_attempt_at = now
        self.last_error = ""
        self.next_attempt_at = None
        self.save(
            update_fields=[
                "status",
                "sent_at",
                "last_attempt_at",
                "last_error",
                "next_attempt_at",
                "updated_at",
            ]
        )
    def mark_failed(self, error: str, retry_at):
        self.status = self.Status.FAILED
        self.attempts += 1
        self.last_attempt_at = timezone.now()
        self.next_attempt_at = retry_at
        self.last_error = error[:2000]
        self.save(
            update_fields=[
                "status",
                "attempts",
                "last_attempt_at",
                "next_attempt_at",
                "last_error",
                "updated_at",
            ]
        )
