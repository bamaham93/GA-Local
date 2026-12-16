from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .sections import SECTIONS_BY_KEY, default_sections


class DigestRecipient(models.Model):
    """One person who gets the store digest email.

    Kept separate from logins: some recipients have no GA-Local account.
    """

    name = models.CharField(max_length=120)
    email = models.EmailField(
        blank=True,
        help_text="Leave blank to use the linked user's email address.",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="digest_recipients",
        help_text="Optional. A linked user gets the stores they are assigned to.",
    )
    stores = models.ManyToManyField(
        "stores.Store",
        blank=True,
        related_name="digest_recipients",
        help_text=(
            "Stores this person gets. When any are picked, these are used; "
            "otherwise the linked user's store assignment is used."
        ),
    )
    sections = models.JSONField(
        default=default_sections,
        blank=True,
        help_text="Sections this person gets.",
    )
    active = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        help_text="When this person was last sent a digest.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "pk"]
        verbose_name = "Digest recipient"

    def __str__(self) -> str:
        return f"{self.name} <{self.address}>" if self.address else self.name

    @property
    def address(self) -> str:
        if self.email:
            return self.email
        return (getattr(self.user, "email", "") or "").strip()

    def clean(self):
        super().clean()
        if not self.email and not (self.user_id and self.user.email):
            raise ValidationError(
                {"email": "Enter an email address, or link a user who has one."}
            )
        unknown = [key for key in self.sections or [] if key not in SECTIONS_BY_KEY]
        if unknown:
            raise ValidationError(
                {"sections": f"Unknown sections: {', '.join(unknown)}"}
            )

    def store_list(self):
        """The active stores this person gets, in name order."""
        from stores.helpers import get_user_stores
        from stores.models import Store

        if self.pk:
            picked = list(self.stores.filter(active=True).order_by("name"))
            if picked:
                return picked
        if self.user_id:
            return list(get_user_stores(self.user).order_by("name"))
        return list(Store.objects.none())


class WebsitePriceChange(models.Model):
    """A website price that changed on a shed or Set Tag item.

    Written when the listings refresh or the Set Tag audit saves a price that
    differs from the one already stored.  A first price is not a change.
    """

    class Kind(models.TextChoices):
        SHED = "shed", "Shed"
        SET_TAG = "set_tag", "Set Tag item"

    kind = models.CharField(max_length=10, choices=Kind.choices, db_index=True)
    object_id = models.PositiveBigIntegerField()
    label = models.CharField(max_length=255, blank=True)
    store = models.ForeignKey(
        "stores.Store",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    old_regular_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    old_sale_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    new_regular_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    new_sale_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    changed_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-changed_at", "-pk"]
        indexes = [models.Index(fields=["kind", "object_id", "changed_at"])]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.get_kind_display()} {self.label}: price changed"
