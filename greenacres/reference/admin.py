from django.contrib import admin

from .models import VendorLink


@admin.register(VendorLink)
class VendorLinkAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "management_only", "manufacturer", "image_url", "order")
    list_editable = ("management_only", "order")
    search_fields = ("name", "description")
    ordering = ("order", "name")
    autocomplete_fields = ("manufacturer",)
    fields = ("name", "url", "description", "image_url", "management_only", "order", "manufacturer")
