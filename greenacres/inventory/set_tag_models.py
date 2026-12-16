"""Manual coordination of lot items with remote marketing and sales teams."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.db.models.functions import Lower


class SetTagCollection(models.Model):
    name = models.CharField(max_length=160, unique=True)
    source_link = models.URLField(
        blank=True, help_text="Optional shared sheet or folder."
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Set Tag collection"

    def __str__(self):
        return self.name


class SetTagItem(models.Model):
    class NotificationMode(models.TextChoices):
        EVERY_SALE = "every_sale", "Every sale"
        SOLD_OUT = "sold_out", "Sold out only"

    collection = models.ForeignKey(
        SetTagCollection,
        on_delete=models.PROTECT,
        related_name="items",
        blank=True,
        null=True,
    )
    item_number = models.CharField("SKU / item number", max_length=120, blank=True)
    description = models.CharField(max_length=255)
    color = models.CharField(max_length=120, blank=True)
    ebms_po_number = models.CharField("EBMS PO number", max_length=80, blank=True)
    ebms_invoice_number = models.CharField(
        "EBMS invoice number", max_length=80, blank=True
    )
    marketing_link = models.URLField("Website / marketing link", blank=True)
    product_url = models.URLField(
        "Product page link",
        blank=True,
        validators=[URLValidator(schemes=["http", "https"])],
    )
    photos_url = models.URLField(
        "Google Drive photos link",
        blank=True,
        validators=[URLValidator(schemes=["http", "https"])],
    )
    quantity_available = models.PositiveIntegerField(default=1)
    quantity_confirmed = models.BooleanField(
        default=True, help_text="Clear when an imported stock count is unknown."
    )
    discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    # Latest prices read from the matched website listing by the Set Tag audit.
    website_regular_price = models.DecimalField(
        "Website retail price",
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        editable=False,
    )
    website_sale_price = models.DecimalField(
        "Website sale price",
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        editable=False,
    )
    website_price_checked_at = models.DateTimeField(
        blank=True, null=True, editable=False
    )
    location = models.CharField(max_length=160, blank=True)
    vendor = models.CharField(max_length=160, blank=True)
    notification_mode = models.CharField(
        max_length=16,
        choices=NotificationMode.choices,
        default=NotificationMode.EVERY_SALE,
    )
    source_row = models.PositiveIntegerField(blank=True, null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["description", "pk"]
        verbose_name = "Set Tag / Set Invoice"
        verbose_name_plural = "Set Tags / Set Invoices"
        constraints = [
            models.UniqueConstraint(
                fields=["collection", "source_row"],
                name="uniq_set_tag_import_row",
            ),
            models.CheckConstraint(
                condition=models.Q(discount_percent__isnull=True)
                | models.Q(discount_percent__gte=0, discount_percent__lte=100),
                name="set_tag_valid_discount",
            ),
        ]

    @property
    def resource_links(self):
        links = []
        for label, value in (
            ("Product page", self.product_url),
            ("Google Drive photos", self.photos_url),
        ):
            if value:
                try:
                    URLValidator(schemes=["http", "https"])(value)
                except ValidationError:
                    continue
                links.append((label, value))
        return links

    @property
    def website_price(self):
        """The price a customer pays on the website: sale if any, else retail."""
        if self.website_sale_price is not None:
            return self.website_sale_price
        return self.website_regular_price

    @property
    def public_link(self):
        return self.marketing_link or (
            self.collection.source_link if self.collection_id else ""
        )

    def __str__(self):
        return (
            f"{self.item_number} — {self.description}"
            if self.item_number
            else self.description
        )


class SetTagSale(models.Model):
    item = models.ForeignKey(SetTagItem, on_delete=models.PROTECT, related_name="sales")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    remaining_quantity = models.PositiveIntegerField()
    sold_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    sold_at = models.DateTimeField(auto_now_add=True)
    note = models.TextField(blank=True)
    submission_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # Snapshot email data so a retry cannot describe a later stock balance or edit.
    notification_context = models.JSONField(default=dict, editable=False)

    class Meta:
        ordering = ["-sold_at", "-pk"]
        verbose_name = "Set Tag sale"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="set_tag_sale_positive"
            ),
        ]

    def __str__(self):
        return f"{self.item}: {self.quantity} sold"


class SetTagEmailRecipient(models.Model):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["email"]
        verbose_name = "Set Tag Email Recipient"
        verbose_name_plural = "Set Tag Email Recipients"
        constraints = [
            models.UniqueConstraint(
                Lower("email"), name="uniq_set_tag_recipient_email"
            ),
        ]

    def __str__(self):
        return self.email


class SetTagPhotoRoot(models.Model):
    """Admin-approved scope; credentials remain in runtime configuration."""

    name = models.CharField(max_length=160)
    folder_id = models.CharField(max_length=160, unique=True)
    collection = models.ForeignKey(
        SetTagCollection, null=True, blank=True, on_delete=models.PROTECT
    )
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class SetTagAuditSnapshot(models.Model):
    source = models.CharField(max_length=20, unique=True)
    data = models.JSONField(default=dict)
