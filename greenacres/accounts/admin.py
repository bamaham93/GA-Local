from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from allauth.socialaccount.models import SocialAccount

from .models import UserEmailCredential, UserProfile


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Store Profile"
    extra = 0


class SocialAccountInline(admin.TabularInline):
    model = SocialAccount
    extra = 0
    can_delete = False
    fields = ("provider", "uid", "last_login", "date_joined")
    readonly_fields = ("provider", "uid", "last_login", "date_joined")


class UserEmailCredentialInline(admin.StackedInline):
    model = UserEmailCredential
    can_delete = True
    extra = 0
    fields = (
        "sender_email",
        "is_enabled",
        "has_app_password",
        "last_tested_at",
        "last_success_at",
        "last_failure_at",
        "last_error",
    )
    readonly_fields = (
        "has_app_password",
        "last_tested_at",
        "last_success_at",
        "last_failure_at",
        "last_error",
    )

    def has_app_password(self, obj):
        return bool(obj and obj.has_app_password)

    has_app_password.boolean = True
    has_app_password.short_description = "App password stored"


class UserAdmin(BaseUserAdmin):
    inlines = [UserProfileInline, UserEmailCredentialInline, SocialAccountInline]


@admin.register(UserEmailCredential)
class UserEmailCredentialAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "sender_email",
        "is_enabled",
        "has_app_password",
        "last_success_at",
        "last_failure_at",
    )
    list_filter = ("is_enabled",)
    search_fields = ("user__username", "user__email", "sender_email")
    readonly_fields = (
        "has_app_password",
        "last_tested_at",
        "last_success_at",
        "last_failure_at",
        "last_error",
        "created_at",
        "updated_at",
    )
    fields = (
        "user",
        "sender_email",
        "is_enabled",
        "has_app_password",
        "last_tested_at",
        "last_success_at",
        "last_failure_at",
        "last_error",
        "created_at",
        "updated_at",
    )

    def has_app_password(self, obj):
        return bool(obj and obj.has_app_password)

    has_app_password.boolean = True
    has_app_password.short_description = "App password stored"


admin.site.unregister(User)
admin.site.register(User, UserAdmin)
