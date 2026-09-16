from django import forms
from django.contrib import admin

from leadtime.models import Manufacturer
from stores.models import Store

from .models import (
    LogisticsLane,
    LogisticsLaneStop,
    LoadRecommendationBatch,
    LoadRecommendationItem,
    LoadRecommendationScoringProfile,
    LoadRule,
)


def _active_locations(model):
    """Return active locations when that lifecycle field is available."""

    queryset = model.objects.order_by("name", "id")
    if any(field.name == "active" for field in model._meta.fields):
        return queryset.filter(active=True)
    return queryset


def _location_label(location):
    details = [location.name]
    if location.code:
        details[-1] = f"{details[-1]} ({location.code})"
    if location.logistics_location:
        details.append(location.logistics_location)
    return " — ".join(details)


def logistics_location_choices():
    """Build readable map-location choices while preserving stored map keys."""

    return [
        (
            "Vendors",
            [
                (f"manufacturer:{manufacturer.pk}", _location_label(manufacturer))
                for manufacturer in _active_locations(Manufacturer)
            ],
        ),
        (
            "Stores",
            [
                (f"store:{store.pk}", _location_label(store))
                for store in _active_locations(Store)
            ],
        ),
    ]


def logistics_location_choices_with_unavailable(*location_keys):
    choices = logistics_location_choices()
    choice_keys = {
        value
        for _group_label, group_choices in choices
        for value, _label in group_choices
    }
    unavailable_choices = [
        (location_key, f"Unavailable location ({location_key})")
        for location_key in location_keys
        if location_key and location_key not in choice_keys
    ]

    choices = [("", "Select a location"), *choices]
    if unavailable_choices:
        choices.append(("Unavailable locations", unavailable_choices))
    return choices


def logistics_location_display(location_key):
    location = LogisticsLane.resolve_location_key(location_key)
    if location is None:
        return f"Unavailable location ({location_key})"
    location_type = "Vendor" if isinstance(location, Manufacturer) else "Store"
    if isinstance(location, Store) and location.is_logistics_hub:
        location_type = "Hub"
    return f"{location_type} — {_location_label(location)}"


class LogisticsLaneAdminForm(forms.ModelForm):
    start_location_key = forms.ChoiceField(label="Start location")
    end_location_key = forms.ChoiceField(label="End location")

    class Meta:
        model = LogisticsLane
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = logistics_location_choices_with_unavailable(
            self.instance.start_location_key,
            self.instance.end_location_key,
        )
        self.fields["start_location_key"].choices = choices
        self.fields["end_location_key"].choices = choices


class LogisticsLaneStopInlineForm(forms.ModelForm):
    location_key = forms.ChoiceField(label="Location")

    class Meta:
        model = LogisticsLaneStop
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sequence"].label = "Stop order"
        self.fields["sequence"].help_text = (
            "1 is the first intermediate stop after the start location; "
            "the final destination is the lane's End location."
        )
        self.fields["location_key"].choices = (
            logistics_location_choices_with_unavailable(self.instance.location_key)
        )


class LogisticsLaneStopInline(admin.TabularInline):
    model = LogisticsLaneStop
    form = LogisticsLaneStopInlineForm
    extra = 1
    fields = ("sequence", "location_key")
    verbose_name = "intermediate stop"
    verbose_name_plural = "intermediate stops"


@admin.register(LogisticsLane)
class LogisticsLaneAdmin(admin.ModelAdmin):
    form = LogisticsLaneAdminForm
    list_display = (
        "label",
        "start_location",
        "end_location",
        "sequence",
        "active",
    )
    list_filter = ("active",)
    list_editable = ("sequence", "active")
    search_fields = ("label", "start_location_key", "end_location_key")
    inlines = [LogisticsLaneStopInline]

    @admin.display(description="Start location", ordering="start_location_key")
    def start_location(self, obj):
        return logistics_location_display(obj.start_location_key)

    @admin.display(description="End location", ordering="end_location_key")
    def end_location(self, obj):
        return logistics_location_display(obj.end_location_key)


@admin.register(LoadRule)
class LoadRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "rule_type", "severity", "enabled", "updated_at")
    list_filter = ("rule_type", "severity", "enabled")
    search_fields = ("name", "slug", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")


@admin.register(LoadRecommendationScoringProfile)
class LoadRecommendationScoringProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "is_default", "enabled", "show_rejected_candidates", "updated_at")
    list_filter = ("is_default", "enabled", "show_rejected_candidates")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("name", "is_default", "enabled", "show_rejected_candidates")}),
        (
            "Positive priorities",
            {
                "fields": (
                    "customer_shed_weight",
                    "gaga_to_order_weight",
                    "wishlist_weight",
                    "space_utilization_weight",
                    "order_age_weight",
                    "clean_deck_fit_weight",
                )
            },
        ),
        (
            "Penalties",
            {
                "fields": (
                    "warning_penalty",
                    "hard_failure_penalty",
                    "top_deck_exception_penalty",
                    "awkward_leftover_space_penalty",
                    "missing_data_penalty",
                )
            },
        ),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )


class LoadRecommendationItemInline(admin.TabularInline):
    model = LoadRecommendationItem
    extra = 0
    fields = ("shed", "recommended", "score", "suggested_deck", "severity", "messages")
    readonly_fields = fields
    can_delete = False


@admin.register(LoadRecommendationBatch)
class LoadRecommendationBatchAdmin(admin.ModelAdmin):
    list_display = ("load", "scoring_profile", "generated_by", "generated_at")
    list_filter = ("generated_at", "scoring_profile")
    search_fields = ("load__year", "load__load_number", "generated_by__username")
    readonly_fields = (
        "load",
        "scoring_profile",
        "scoring_snapshot",
        "generated_by",
        "generated_at",
    )
    inlines = [LoadRecommendationItemInline]

    def has_add_permission(self, request):
        return False
