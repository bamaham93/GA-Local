from django.db import models
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


class Notification(models.Model):
    """
    Persistent user notifications with context linking.
    
    Supports manual dismissal and severity-based styling.
    Context links to any model instance using GenericForeignKey.
    """
    
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"
    
    # Message content
    message = models.TextField(help_text="Notification message to display")
    severity = models.CharField(
        max_length=10,
        choices=Severity.choices,
        default=Severity.INFO,
        db_index=True,
        help_text="Severity level: info, warning, or error"
    )
    category = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Category for filtering (e.g., 'load_validation', 'inventory_alert')"
    )
    
    # User relationship (null=True for system-wide notifications)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
        help_text="User this notification is for (null for system-wide)"
    )
    
    # Context linking (what is this notification about?)
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Type of the related object"
    )
    object_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="ID of the related object"
    )
    context_object = GenericForeignKey("content_type", "object_id")
    
    # State tracking
    dismissed = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Whether user has dismissed this notification"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        help_text="When the notification was created"
    )
    dismissed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the notification was dismissed"
    )
    
    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "dismissed", "-created_at"]),
            models.Index(fields=["category", "dismissed"]),
            models.Index(fields=["severity", "dismissed"]),
        ]
    
    def __str__(self):
        return f"{self.severity.upper()}: {self.message[:50]}"
    
    def dismiss(self):
        """Mark this notification as dismissed."""
        from django.utils import timezone
        self.dismissed = True
        self.dismissed_at = timezone.now()
        self.save(update_fields=["dismissed", "dismissed_at"])
