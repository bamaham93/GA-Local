from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class LogisticsLane(models.Model):
    """A fixed, illustrative lane through existing logistics locations."""

    label = models.CharField(max_length=120)
    start_location_key = models.CharField(
        max_length=80,
        help_text="Existing map key such as manufacturer:3 or store:5.",
    )
    end_location_key = models.CharField(
        max_length=80,
        help_text="Existing map key such as manufacturer:3 or store:5.",
    )
    sequence = models.PositiveSmallIntegerField(
        default=0,
        help_text="Display and transition order when a route contains multiple lanes.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sequence", "label", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["start_location_key", "end_location_key"],
                name="uniq_logistics_lane_endpoints",
            ),
            models.CheckConstraint(
                condition=~Q(start_location_key=models.F("end_location_key")),
                name="logistics_lane_distinct_endpoints",
            ),
        ]

    def __str__(self) -> str:
        return self.label

    @staticmethod
    def resolve_location_key(value: str):
        try:
            kind, raw_id = value.split(":", 1)
            object_id = int(raw_id)
        except (AttributeError, TypeError, ValueError):
            return None
        if object_id < 1:
            return None
        if kind == "manufacturer":
            from leadtime.models import Manufacturer

            return Manufacturer.objects.filter(pk=object_id).first()
        if kind == "store":
            from stores.models import Store

            return Store.objects.filter(pk=object_id).first()
        return None

    def clean(self):
        super().clean()
        errors = {}
        for field_name in ("start_location_key", "end_location_key"):
            value = getattr(self, field_name)
            if self.resolve_location_key(value) is None:
                errors[field_name] = (
                    "Use an existing manufacturer:<id> or store:<id> map location."
                )
        if self.start_location_key == self.end_location_key:
            errors["end_location_key"] = "A lane must end at a different location."
        if self.pk:
            stop_keys = set(self.stops.values_list("location_key", flat=True))
            if self.start_location_key in stop_keys:
                errors["start_location_key"] = (
                    "A lane's start cannot also be an intermediate stop."
                )
            if self.end_location_key in stop_keys:
                errors["end_location_key"] = (
                    "A lane's end cannot also be an intermediate stop."
                )
        if errors:
            raise ValidationError(errors)

    @property
    def location_keys(self) -> list[str]:
        """The ordered route, including endpoints and intermediate stops."""
        return [
            self.start_location_key,
            *(stop.location_key for stop in self.stops.all()),
            self.end_location_key,
        ]


class LogisticsLaneStop(models.Model):
    """An ordered intermediate stop on an illustrative logistics lane."""

    lane = models.ForeignKey(
        LogisticsLane,
        on_delete=models.CASCADE,
        related_name="stops",
    )
    location_key = models.CharField(
        max_length=80,
        help_text="Existing map key such as manufacturer:3 or store:5.",
    )
    sequence = models.PositiveSmallIntegerField(
        default=1,
        help_text="Stop order after the lane's starting location.",
    )

    class Meta:
        ordering = ["sequence", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["lane", "sequence"],
                name="uniq_logistics_lane_stop_sequence",
            ),
            models.UniqueConstraint(
                fields=["lane", "location_key"],
                name="uniq_logistics_lane_stop_location",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.lane}: stop {self.sequence}"

    def clean(self):
        super().clean()
        errors = {}
        if LogisticsLane.resolve_location_key(self.location_key) is None:
            errors["location_key"] = (
                "Use an existing manufacturer:<id> or store:<id> map location."
            )

        lane = self._state.fields_cache.get("lane")
        if lane is None and self.lane_id:
            lane = self.lane
        if lane and self.location_key in {
            lane.start_location_key,
            lane.end_location_key,
        }:
            errors["location_key"] = (
                "An intermediate stop cannot duplicate the lane's start or end."
            )
        if errors:
            raise ValidationError(errors)


class LoadRule(models.Model):
    class RuleType(models.TextChoices):
        MAX_LOAD_LENGTH = "max_load_length", "Maximum total load length"
        DECK_CAPACITY = "deck_capacity", "Deck capacity"
        HEIGHT_CONSTRAINT = "height_constraint", "Height constraint"

    class Severity(models.TextChoices):
        HARD_FAIL = "hard_fail", "Hard fail"
        WARNING = "warning", "Warning"
        INFO = "info", "Info"

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    rule_type = models.CharField(max_length=50, choices=RuleType.choices)
    severity = models.CharField(
        max_length=20, choices=Severity.choices, default=Severity.WARNING
    )
    enabled = models.BooleanField(default=True)
    config = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class LoadRecommendationScoringProfile(models.Model):
    name = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    show_rejected_candidates = models.BooleanField(
        default=False,
        help_text=(
            "Show a Not Recommended section for sheds blocked by hard validation "
            "failures."
        ),
    )

    customer_shed_weight = models.IntegerField(
        default=1000,
        help_text="How strongly CrossCut should prefer sheds tied to customer orders.",
    )
    gaga_to_order_weight = models.IntegerField(
        default=300,
        help_text="How strongly CrossCut should prefer Green Acres to-order sheds.",
    )
    wishlist_weight = models.IntegerField(
        default=100,
        help_text="Reserved for future wishlist fill recommendations.",
    )
    space_utilization_weight = models.IntegerField(
        default=10,
        help_text="How strongly CrossCut should prefer sheds that use remaining space.",
    )
    order_age_weight = models.IntegerField(
        default=1,
        help_text="Points per day since the shed was ordered.",
    )
    clean_deck_fit_weight = models.IntegerField(
        default=100,
        help_text="Bonus when the shed fits a deck without warning-level exceptions.",
    )
    warning_penalty = models.IntegerField(
        default=-200,
        help_text="Penalty applied for each warning returned by load validation.",
    )
    hard_failure_penalty = models.IntegerField(
        default=-999999,
        help_text="Score used for hard-failing candidates; they are not recommended.",
    )
    top_deck_exception_penalty = models.IntegerField(
        default=-150,
        help_text="Penalty for candidates that require top-deck overhang or jackstands.",
    )
    awkward_leftover_space_penalty = models.IntegerField(
        default=-100,
        help_text="Penalty when a candidate leaves a small, hard-to-use space gap.",
    )
    missing_data_penalty = models.IntegerField(
        default=-250,
        help_text="Penalty when critical planning data is missing.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_default"],
                condition=Q(is_default=True),
                name="uniq_default_load_recommendation_profile",
            )
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            (
                LoadRecommendationScoringProfile.objects.exclude(pk=self.pk)
                .filter(is_default=True)
                .update(is_default=False)
            )

    @classmethod
    def get_default(cls) -> "LoadRecommendationScoringProfile":
        profile = cls.objects.filter(enabled=True, is_default=True).first()
        if profile:
            return profile
        profile = cls.objects.filter(enabled=True).first()
        if profile:
            return profile
        return cls.objects.create(name="Balanced Default", is_default=True)

    def scoring_snapshot(self) -> dict:
        return {
            "name": self.name,
            "customer_shed_weight": self.customer_shed_weight,
            "gaga_to_order_weight": self.gaga_to_order_weight,
            "wishlist_weight": self.wishlist_weight,
            "space_utilization_weight": self.space_utilization_weight,
            "order_age_weight": self.order_age_weight,
            "clean_deck_fit_weight": self.clean_deck_fit_weight,
            "warning_penalty": self.warning_penalty,
            "hard_failure_penalty": self.hard_failure_penalty,
            "top_deck_exception_penalty": self.top_deck_exception_penalty,
            "awkward_leftover_space_penalty": self.awkward_leftover_space_penalty,
            "missing_data_penalty": self.missing_data_penalty,
            "show_rejected_candidates": self.show_rejected_candidates,
        }

    def reset_to_defaults(self) -> None:
        defaults = LoadRecommendationScoringProfile()
        for field in (
            "customer_shed_weight",
            "gaga_to_order_weight",
            "wishlist_weight",
            "space_utilization_weight",
            "order_age_weight",
            "clean_deck_fit_weight",
            "warning_penalty",
            "hard_failure_penalty",
            "top_deck_exception_penalty",
            "awkward_leftover_space_penalty",
            "missing_data_penalty",
        ):
            setattr(self, field, getattr(defaults, field))


class LoadRecommendationBatch(models.Model):
    load = models.ForeignKey(
        "inventory.TruckLoad",
        on_delete=models.CASCADE,
        related_name="recommendation_batches",
    )
    scoring_profile = models.ForeignKey(
        LoadRecommendationScoringProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    scoring_snapshot = models.JSONField(default=dict, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self) -> str:
        return f"Recommendations for {self.load} at {timezone.localtime(self.generated_at):%Y-%m-%d %H:%M}"


class LoadRecommendationItem(models.Model):
    class Deck(models.TextChoices):
        TOP = "top", "Top"
        LOWER = "lower", "Lower"
        NONE = "", "None"

    batch = models.ForeignKey(
        LoadRecommendationBatch, on_delete=models.CASCADE, related_name="items"
    )
    shed = models.ForeignKey(
        "inventory.Shed",
        on_delete=models.CASCADE,
        related_name="load_recommendation_items",
    )
    recommended = models.BooleanField(default=True)
    score = models.IntegerField(default=0)
    suggested_deck = models.CharField(
        max_length=10, choices=Deck.choices, blank=True, default=""
    )
    severity = models.CharField(max_length=20, blank=True, default="")
    messages = models.JSONField(default=list, blank=True)
    validation_snapshot = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recommended", "-score", "shed__serial"]
        indexes = [
            models.Index(fields=["recommended", "score"]),
            models.Index(fields=["suggested_deck"]),
        ]

    def __str__(self) -> str:
        return f"{self.shed} recommendation for {self.batch.load}"


class ClampDecision(models.Model):
    """One roof clamp choice by the planner. Rows are added, never edited."""

    class Choice(models.TextChoices):
        YES = "yes", "Clamps required"
        NO = "no", "No clamps"
        UNSET = "unset", "Review clamps"

    class Suggestion(models.TextChoices):
        REQUIRED = "required", "Clamps required"
        REVIEW = "review", "Review required"
        NOT_REQUIRED = "not_required", "Not required"
        NOT_APPLICABLE = "not_applicable", "Not applicable"

    load = models.ForeignKey(
        "inventory.TruckLoad", on_delete=models.CASCADE, related_name="clamp_decisions"
    )
    shed = models.ForeignKey(
        "inventory.Shed", on_delete=models.CASCADE, related_name="clamp_decisions"
    )
    choice = models.CharField(max_length=5, choices=Choice.choices)
    suggestion = models.CharField(
        max_length=14,
        choices=Suggestion.choices,
        blank=True,
        help_text="What CrossCut suggested at the time. Blank if none was shown.",
    )
    suggestion_reason = models.CharField(max_length=400, blank=True)
    note = models.CharField(
        max_length=300, blank=True, help_text="The planner's reason."
    )
    policy_version = models.CharField(max_length=40)
    conditions = models.CharField(
        max_length=64,
        blank=True,
        help_text="Fingerprint of the shed, the item ahead and the trailer.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.shed_id} on load {self.load_id}: {self.get_choice_display()}"


class LoadingBriefSettings(models.Model):
    """One row. Staff change it on the Loading Brief settings page."""

    class Mode(models.TextChoices):
        REMIND = "remind", "Remind me, and I send it"
        AUTO = "auto", "Send it automatically"

    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.REMIND)
    days_before = models.PositiveSmallIntegerField(
        default=2, help_text="Days before pickup the Loading Brief is due."
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    @classmethod
    def current(cls):
        return cls.objects.first() or cls()

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)


class LoadingBriefSend(models.Model):
    """Who was sent a load's Loading Brief, and which trailer plan it showed."""

    load = models.ForeignKey(
        "inventory.TruckLoad", on_delete=models.CASCADE, related_name="brief_sends"
    )
    emails = models.JSONField(default=list)
    plan_key = models.CharField(max_length=64)
    automatic = models.BooleanField(default=False)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
