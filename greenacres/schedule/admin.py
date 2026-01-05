from django.contrib import admin

from .models import CalendarEvent


@admin.register(CalendarEvent)
class CalendarEventAdmin(admin.ModelAdmin):
    list_display = (
        "display_title",
        "kind",
        "status",
        "start_dt",
        "truckload",
        "updated_at",
    )
    list_filter = ("kind", "status", "all_day")
    search_fields = ("title", "notes")
    autocomplete_fields = ("truckload", "created_by", "updated_by")
