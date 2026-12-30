from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower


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
        help_text="Severity level: info, warning, or error",
    )
    category = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Category for filtering (e.g., 'load_validation', 'inventory_alert')",
    )

    # User relationship (null=True for system-wide notifications)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
        help_text="User this notification is for (null for system-wide)",
    )

    # Context linking (what is this notification about?)
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Type of the related object",
    )
    object_id = models.PositiveIntegerField(
        null=True, blank=True, help_text="ID of the related object"
    )
    context_object = GenericForeignKey("content_type", "object_id")

    # State tracking
    dismissed = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Whether user has dismissed this notification",
    )
    created_at = models.DateTimeField(
        auto_now_add=True, db_index=True, help_text="When the notification was created"
    )
    dismissed_at = models.DateTimeField(
        null=True, blank=True, help_text="When the notification was dismissed"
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


class RecipientList(models.Model):
    """A named, reusable list of internal email recipients."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def active_emails(self) -> list[str]:
        from .dispatch import dedupe_addresses

        return dedupe_addresses(
            self.members.filter(active=True).values_list("email", flat=True)
        )


class RecipientListMember(models.Model):
    recipient_list = models.ForeignKey(
        RecipientList, on_delete=models.CASCADE, related_name="members"
    )
    email = models.EmailField()
    name = models.CharField(max_length=120, blank=True)
    active = models.BooleanField(
        default=True, help_text="Turn off to pause email without losing the address."
    )

    class Meta:
        ordering = ["email"]
        constraints = [
            models.UniqueConstraint(
                "recipient_list",
                Lower("email"),
                name="uniq_recipient_list_email_ci",
                violation_error_message="This address is already on the list.",
            )
        ]

    def __str__(self):
        return f"{self.name} <{self.email}>" if self.name else self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip()
        super().save(*args, **kwargs)


class NotificationRule(models.Model):
    """Connects one event to one template and audience. Off until turned on."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(
        max_length=80,
        unique=True,
        help_text="Identifies this rule in delivery history. Do not reuse a slug.",
    )
    event_type = models.CharField(max_length=32, db_index=True)
    template_key = models.CharField(max_length=80)
    enabled = models.BooleanField(default=False)
    recipient_list = models.ForeignKey(
        RecipientList,
        on_delete=models.PROTECT,
        related_name="rules",
        verbose_name="Always send to",
    )
    optional_recipient_list = models.ForeignKey(
        RecipientList,
        on_delete=models.PROTECT,
        related_name="optional_rules",
        null=True,
        blank=True,
        verbose_name="Optional recipients",
        help_text="Offered as unchecked choices when staff send this message by hand.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_type", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        from .events import get_event

        try:
            definition = get_event(self.event_type)
        except LookupError as exc:
            raise ValidationError({"event_type": str(exc)}) from exc
        if self.template_key not in definition.templates:
            raise ValidationError(
                {"template_key": f"Choose a template made for {definition.label}."}
            )

    def recipients(self) -> list[str]:
        return self.recipient_list.active_emails()

    def optional_recipients(self) -> list[str]:
        """Optional addresses that are not already always included."""
        if self.optional_recipient_list is None:
            return []
        always = {email.lower() for email in self.recipients()}
        return [
            email
            for email in self.optional_recipient_list.active_emails()
            if email.lower() not in always
        ]


from .email_models import (  # noqa: E402,F401
    EmailSection,
    EmailTemplate,
    Person,
    PersonCategory,
)
