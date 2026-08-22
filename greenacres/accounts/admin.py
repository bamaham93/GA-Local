from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from allauth.socialaccount.models import SocialAccount

from .models import UserEmailCredential, UserEmailCredentialSettings, UserProfile


class UserEmailCredentialAdminForm(forms.ModelForm):
    app_password = forms.CharField(
        label="Google App Password",
        required=False,
        help_text="Leave blank to keep the currently stored app password.",
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "Leave blank to keep current password",
            }
        ),
    )

    class Meta:
        model = UserEmailCredential
        fields = "__all__"

    def clean_app_password(self):
        app_password = self.cleaned_data.get("app_password", "")
        return "".join(app_password.split())

    def clean(self):
        cleaned = super().clean()
        app_password = cleaned.get("app_password", "")
        enabled = cleaned.get("is_enabled")
        has_existing_password = bool(
            self.instance and self.instance.pk and self.instance.has_app_password
        )
        if enabled and not has_existing_password and not app_password:
            self.add_error(
                "app_password",
                "Enter the Google App Password before enabling SMTP sending.",
            )
        return cleaned

    def save(self, commit=True):
        credential = super().save(commit=False)
        app_password = self.cleaned_data.get("app_password", "")
        if app_password:
            credential.set_app_password(app_password)
        if commit:
            credential.save()
            self.save_m2m()
        return credential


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
    form = UserEmailCredentialAdminForm
    can_delete = True
    extra = 0
    fields = (
        "sender_email",
        "app_password",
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
    form = UserEmailCredentialAdminForm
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
        "app_password",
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


@admin.register(UserEmailCredentialSettings)
class UserEmailCredentialSettingsAdmin(admin.ModelAdmin):
    list_display = ("global_smtp_user", "global_sender_email", "updated_at")
    fields = ("global_smtp_user", "global_sender_email", "updated_at")
    readonly_fields = ("global_sender_email", "updated_at")
    autocomplete_fields = ("global_smtp_user",)

    def has_add_permission(self, request):
        if UserEmailCredentialSettings.objects.exists():
            return False
        return super().has_add_permission(request)

    def global_sender_email(self, obj):
        if not obj or not obj.global_smtp_user_id:
            return "No global SMTP user selected"
        credential = getattr(obj.global_smtp_user, "email_credential", None)
        if credential and credential.is_enabled and credential.has_app_password:
            return credential.sender_email
        return "No enabled SMTP credential for selected user"

    global_sender_email.short_description = "Global sender credential"


admin.site.unregister(User)
admin.site.register(User, UserAdmin)
