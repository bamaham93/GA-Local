from django.contrib import admin

from .models import VendorLink


@admin.register(VendorLink)
class VendorLinkAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "manufacturer", "image_url", "order")
    list_editable = ("order",)
    search_fields = ("name", "description")
    ordering = ("order", "name")
    autocomplete_fields = ("manufacturer",)
    fields = ("name", "url", "description", "image_url", "order", "manufacturer")
