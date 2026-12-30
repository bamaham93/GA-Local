"""People, categories and the emails staff build from sections (issue #590, Phase 4).

- A **person** can be in any number of **categories**.
- An **email** belongs to one event and goes to chosen categories.
- A **section** of that email goes to everyone on it, or only to some categories.

What each person receives is worked out in ``notifications.compose``.
"""

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class PersonCategory(models.Model):
    # Ordering a load depends on this one: its email decides whether the load is ordered.
    SHOP = "shop"

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "name"]
        verbose_name = "People category"
        verbose_name_plural = "People categories"

    def __str__(self):
        return self.name


class Person(models.Model):
    """Someone CrossCut can email. They do not need a login."""

    name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    active = models.BooleanField(
        default=True, help_text="Turn off to pause email without losing the person."
    )
    categories = models.ManyToManyField(
        PersonCategory, blank=True, related_name="people"
    )
    driver = models.OneToOneField(
        "inventory.TruckLoadDriver",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="person",
        help_text="Lets a load's driver be emailed.",
    )
    source = models.CharField(
        max_length=200, blank=True, help_text="Which older list they were copied from."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "pk"]
        verbose_name_plural = "People"
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="uniq_person_email_ci",
                violation_error_message="Someone already has this address.",
            )
        ]

    def __str__(self):
        return f"{self.name} <{self.email}>" if self.email else self.name

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip()
        super().save(*args, **kwargs)


class EmailTemplate(models.Model):
    """One email staff build. It sends nothing until it is turned on."""

    name = models.CharField(max_length=120)
    event_type = models.CharField(max_length=32, db_index=True)
    subject = models.CharField(max_length=200)
    enabled = models.BooleanField(default=False)
    categories = models.ManyToManyField(
        PersonCategory, blank=True, related_name="emails"
    )
    # Counts saves, so two people editing at once cannot overwrite each other.
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class EmailSection(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Text"
        PART = "part", "From CrossCut"

    template = models.ForeignKey(
        EmailTemplate, on_delete=models.CASCADE, related_name="sections"
    )
    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    part = models.CharField(max_length=60, blank=True)
    heading = models.CharField(max_length=120, blank=True)
    text = models.TextField(blank=True)
    everyone = models.BooleanField(default=True)
    categories = models.ManyToManyField(PersonCategory, blank=True, related_name="+")

    class Meta:
        ordering = ["position", "pk"]
