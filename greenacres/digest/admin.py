from django import forms
from django.contrib import admin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import DigestRecipient, WebsitePriceChange
from .sections import SECTION_CHOICES


class DigestRecipientForm(forms.ModelForm):
    sections = forms.MultipleChoiceField(
        choices=SECTION_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="Sections this person gets. Empty sections are left out of the email.",
    )

    class Meta:
        model = DigestRecipient
        fields = ["name", "email", "user", "active", "stores", "sections"]


@admin.register(DigestRecipient)
class DigestRecipientAdmin(admin.ModelAdmin):
    form = DigestRecipientForm
    list_display = (
        "name",
        "address_display",
        "stores_display",
        "active",
        "last_sent_at",
    )
    list_filter = ("active", "stores")
    search_fields = ("name", "email", "user__username", "user__email")
    filter_horizontal = ("stores",)
    autocomplete_fields = ("user",)
    readonly_fields = ("last_sent_at", "preview_link")
    fieldsets = (
        (None, {"fields": ("name", "email", "user", "active")}),
        ("What they get", {"fields": ("stores", "sections")}),
        ("History", {"fields": ("last_sent_at", "preview_link")}),
    )

    @admin.display(description="Email")
    def address_display(self, obj):
        return obj.address

    @admin.display(description="Stores")
    def stores_display(self, obj):
        return ", ".join(store.name for store in obj.store_list()) or "-"

    @admin.display(description="Preview")
    def preview_link(self, obj):
        if not obj.pk:
            return "Save first to preview."
        url = reverse("admin:digest_digestrecipient_preview", args=[obj.pk])
        return format_html(
            '<a href="{}" target="_blank">Preview their next digest</a> (sends nothing)',
            url,
        )

    def get_urls(self):
        return [
            path(
                "<int:pk>/preview/",
                self.admin_site.admin_view(self.preview_view),
                name="digest_digestrecipient_preview",
            ),
            *super().get_urls(),
        ]

    def preview_view(self, request, pk):
        from . import render
        from .build import build_digest
        from .tasks import digest_window

        recipient = get_object_or_404(DigestRecipient, pk=pk)
        if not self.has_view_permission(request, recipient):
            return HttpResponse(status=403)
        start, end = digest_window(recipient, now=timezone.now())
        digest = build_digest(recipient, start=start, end=end)
        if digest.is_empty:
            return HttpResponse(
                "Nothing to show for this person right now, so no email would be sent.",
                content_type="text/plain",
            )
        return HttpResponse(render.html(digest))


@admin.register(WebsitePriceChange)
class WebsitePriceChangeAdmin(admin.ModelAdmin):
    list_display = (
        "changed_at",
        "kind",
        "label",
        "store",
        "old_regular_price",
        "old_sale_price",
        "new_regular_price",
        "new_sale_price",
    )
    list_filter = ("kind", "store")
    search_fields = ("label",)
    date_hierarchy = "changed_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
