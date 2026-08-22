from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import models
from django.utils import timezone


class UserProfile(models.Model):
    """Extended profile for a user, providing store-level defaults."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="userprofile",
    )
    default_store = models.ForeignKey(
        "stores.Store",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="The store used as the default context for this user.",
    )

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"Profile({self.user.username})"


def _smtp_credential_fernet() -> Fernet:
    key = getattr(settings, "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY", "")
    if not key:
        raise ImproperlyConfigured(
            "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY is required to store SMTP app passwords."
        )
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise ImproperlyConfigured(
            "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY must be a valid Fernet key."
        ) from exc


class UserEmailCredential(models.Model):
    """Encrypted per-user SMTP sender credential."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="email_credential",
    )
    sender_email = models.EmailField()
    encrypted_app_password = models.TextField(blank=True)
    is_enabled = models.BooleanField(default=False)
    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User Email Credential"
        verbose_name_plural = "User Email Credentials"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.user.username} SMTP credential"

    @property
    def has_app_password(self) -> bool:
        return bool(self.encrypted_app_password)

    def set_app_password(self, app_password: str) -> None:
        self.encrypted_app_password = _smtp_credential_fernet().encrypt(
            app_password.encode("utf-8")
        ).decode("utf-8")

    def get_app_password(self) -> str:
        if not self.encrypted_app_password:
            return ""
        try:
            return _smtp_credential_fernet().decrypt(
                self.encrypted_app_password.encode("utf-8")
            ).decode("utf-8")
        except InvalidToken as exc:
            raise ValidationError(
                "Stored SMTP app password could not be decrypted."
            ) from exc

    def mark_test_success(self) -> None:
        now = timezone.now()
        self.last_tested_at = now
        self.last_success_at = now
        self.last_error = ""
        self.save(
            update_fields=[
                "last_tested_at",
                "last_success_at",
                "last_error",
                "updated_at",
            ]
        )

    def mark_test_failure(self, error_message: str) -> None:
        now = timezone.now()
        self.last_tested_at = now
        self.last_failure_at = now
        self.last_error = error_message[:500]
        self.save(
            update_fields=[
                "last_tested_at",
                "last_failure_at",
                "last_error",
                "updated_at",
            ]
        )


class UserEmailCredentialSettings(models.Model):
    """Global settings for database-backed SMTP credential workflows."""

    singleton_key = models.CharField(
        max_length=20,
        default="default",
        unique=True,
        editable=False,
    )
    global_smtp_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text=(
            "Fallback user whose enabled SMTP credential is used when the "
            "acting user has not configured one."
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Email Credential Setting"
        verbose_name_plural = "Email Credential Settings"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return "Email credential settings"

    @classmethod
    def load(cls) -> "UserEmailCredentialSettings":
        settings_obj, _created = cls.objects.get_or_create(singleton_key="default")
        return settings_obj
