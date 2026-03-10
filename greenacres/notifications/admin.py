from django.contrib import admin
from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """Admin interface for Notifications."""
    
    list_display = [
        "id",
        "message_preview",
        "severity",
        "category",
        "user",
        "dismissed",
        "created_at",
    ]
    list_filter = [
        "severity",
        "category",
        "dismissed",
        "created_at",
    ]
    search_fields = [
        "message",
        "category",
        "user__username",
    ]
    readonly_fields = [
        "created_at",
        "dismissed_at",
        "content_type",
        "object_id",
    ]
    date_hierarchy = "created_at"
    
    def message_preview(self, obj):
        """Show first 60 chars of message."""
        return obj.message[:60] + ("..." if len(obj.message) > 60 else "")
    message_preview.short_description = "Message"
    
    actions = ["mark_dismissed", "mark_undismissed"]
    
    def mark_dismissed(self, request, queryset):
        """Bulk dismiss notifications."""
        count = queryset.filter(dismissed=False).count()
        for notification in queryset.filter(dismissed=False):
            notification.dismiss()
        self.message_user(request, f"Dismissed {count} notification(s).")
    mark_dismissed.short_description = "Dismiss selected notifications"
    
    def mark_undismissed(self, request, queryset):
        """Bulk un-dismiss notifications."""
        count = queryset.update(dismissed=False, dismissed_at=None)
        self.message_user(request, f"Un-dismissed {count} notification(s).")
    mark_undismissed.short_description = "Un-dismiss selected notifications"
