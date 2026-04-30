from django.contrib import admin

from .models import VendorLink


@admin.register(VendorLink)
class VendorLinkAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "image_url", "order")
    list_editable = ("order",)
    search_fields = ("name", "description")
    ordering = ("order", "name")
