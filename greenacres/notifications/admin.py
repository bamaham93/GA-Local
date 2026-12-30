from django import forms
from django.contrib import admin

from .events import event_choices, template_choices
from .models import (
    Notification,
    NotificationRule,
    Person,
    PersonCategory,
    RecipientList,
    RecipientListMember,
)


class RecipientListMemberInline(admin.TabularInline):
    model = RecipientListMember
    extra = 1
    fields = ("email", "name", "active")


@admin.register(RecipientList)
class RecipientListAdmin(admin.ModelAdmin):
    list_display = ("name", "active_count", "description", "updated_at")
    search_fields = ("name", "description", "members__email", "members__name")
    inlines = (RecipientListMemberInline,)

    @admin.display(description="Active addresses")
    def active_count(self, obj):
        return len(obj.active_emails())

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": ("name",)}


class NotificationRuleForm(forms.ModelForm):
    event_type = forms.ChoiceField(label="Event")
    template_key = forms.ChoiceField(label="Template")

    class Meta:
        model = NotificationRule
        fields = (
            "name",
            "slug",
            "event_type",
            "template_key",
            "recipient_list",
            "optional_recipient_list",
            "enabled",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["event_type"].choices = event_choices()
        self.fields["template_key"].choices = template_choices()


@admin.register(NotificationRule)
class NotificationRuleAdmin(admin.ModelAdmin):
    form = NotificationRuleForm
    list_display = ("name", "event_type", "recipient_list", "enabled", "updated_at")
    list_filter = ("event_type", "enabled")
    search_fields = ("name", "slug")

    def get_readonly_fields(self, request, obj=None):
        # Delivery history refers to the slug.
        return ("slug",) if obj else ()

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": ("name",)}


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


@admin.register(PersonCategory)
class PersonCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "position")
    prepopulated_fields = {"slug": ("name",)}

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else self.prepopulated_fields

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def has_delete_permission(self, request, obj=None):
        # Ordering a load needs the Shop category.
        if obj is not None and obj.slug == PersonCategory.SHOP:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "active", "driver")
    list_filter = ("active", "categories")
    search_fields = ("name", "email")
    filter_horizontal = ("categories",)
    readonly_fields = ("source",)
