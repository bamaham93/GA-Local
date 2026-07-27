from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from allauth.socialaccount.models import SocialAccount

from .models import UserProfile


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


class UserAdmin(BaseUserAdmin):
    inlines = [UserProfileInline, SocialAccountInline]


admin.site.unregister(User)
admin.site.register(User, UserAdmin)
