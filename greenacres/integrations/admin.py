from django.contrib import admin

from .models import TwentySyncEvent


@admin.register(TwentySyncEvent)
class TwentySyncEventAdmin(admin.ModelAdmin):
    list_display = (
        "source_model",
        "source_object_id",
        "action",
        "status",
        "attempts",
        "created_at",
        "next_attempt_at",
        "sent_at",
    )
    list_filter = ("status", "action", "source_model")
    search_fields = ("event_id", "source_object_id", "source_label", "last_error")
    readonly_fields = (
        "event_id",
        "source_content_type",
        "source_model",
        "source_object_id",
        "source_label",
        "action",
        "payload",
        "status",
        "attempts",
        "last_error",
        "last_attempt_at",
        "next_attempt_at",
        "sent_at",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)
