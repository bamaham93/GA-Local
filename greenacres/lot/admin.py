from django.contrib import admin

from .models import LotMoveTask, LotZone


@admin.register(LotZone)
class LotZoneAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "is_active", "description")
    list_filter = ("is_active",)
    search_fields = ("name",)
    ordering = ("sort_order", "name")


@admin.register(LotMoveTask)
class LotMoveTaskAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "shed",
        "from_zone",
        "to_zone",
        "status",
        "priority",
        "requested_by",
        "assigned_to",
        "requested_at",
    )
    list_filter = ("status", "priority", "from_zone", "to_zone")
    search_fields = ("shed__serial", "reason", "notes", "worker_notes")
    readonly_fields = ("requested_at", "started_at", "completed_at")
    autocomplete_fields = ["shed"]
    ordering = ("priority", "-requested_at")
    date_hierarchy = "requested_at"
