from django.contrib import admin

from .models import LeadTime, Manufacturer


@admin.register(Manufacturer)
class ManufacturerAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "description"]
    search_fields = ["name", "code"]


@admin.register(LeadTime)
class LeadTimeAdmin(admin.ModelAdmin):
    list_display = ["manufacturer", "product_line", "leadtime_units", "lead_time"]
    list_filter = ["manufacturer"]
