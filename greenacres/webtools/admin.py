# webtools/admin.py
from django.contrib import admin, messages

from .models import SerialAlias


@admin.register(SerialAlias)
class SerialAliasAdmin(admin.ModelAdmin):
    list_display = ("photo_serial", "actual_serial", "active", "updated_at")
    list_filter = ("active",)
    search_fields = ("photo_serial", "actual_serial", "note")
    ordering = ("-updated_at",)
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50

    fieldsets = (
        (None, {"fields": ("photo_serial", "actual_serial", "active")}),
        ("Details", {"fields": ("note",)}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    actions = ["activate_selected", "deactivate_selected", "validate_actual_serials"]

    def activate_selected(self, request, queryset):
        updated = queryset.update(active=True)
        self.message_user(
            request, f"Activated {updated} alias(es).", level=messages.SUCCESS
        )

    activate_selected.short_description = "Activate selected aliases"

    def deactivate_selected(self, request, queryset):
        updated = queryset.update(active=False)
        self.message_user(
            request, f"Deactivated {updated} alias(es).", level=messages.SUCCESS
        )

    deactivate_selected.short_description = "Deactivate selected aliases"

    def validate_actual_serials(self, request, queryset):
        """
        Checks that each alias.actual_serial exists in inventory (Shed.serial).
        """
        from inventory.models import (
            Shed,  # local import to avoid circulars at import time
        )

        missing = []
        for alias in queryset:
            if not Shed.objects.filter(serial=alias.actual_serial).exists():
                missing.append(f"{alias.photo_serial} → {alias.actual_serial}")
        if missing:
            self.message_user(
                request,
                "These aliases point to non-existent Shed serials: "
                + "; ".join(missing),
                level=messages.WARNING,
            )
        else:
            self.message_user(
                request,
                "All selected aliases point to existing Shed serials.",
                level=messages.SUCCESS,
            )

    validate_actual_serials.short_description = (
        "Validate selected aliases against inventory"
    )
