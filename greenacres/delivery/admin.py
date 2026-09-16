from django.contrib import admin

from .models import (
    LogisticsLane,
    LogisticsLaneStop,
    LoadRecommendationBatch,
    LoadRecommendationItem,
    LoadRecommendationScoringProfile,
    LoadRule,
)


class LogisticsLaneStopInline(admin.TabularInline):
    model = LogisticsLaneStop
    extra = 1
    fields = ("sequence", "location_key")
    verbose_name = "intermediate stop"
    verbose_name_plural = "intermediate stops"


@admin.register(LogisticsLane)
class LogisticsLaneAdmin(admin.ModelAdmin):
    list_display = (
        "label",
        "start_location_key",
        "end_location_key",
        "sequence",
        "active",
    )
    list_filter = ("active",)
    list_editable = ("sequence", "active")
    search_fields = ("label", "start_location_key", "end_location_key")
    inlines = [LogisticsLaneStopInline]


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
