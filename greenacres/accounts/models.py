from django.contrib.auth.models import User
from django.db import models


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
