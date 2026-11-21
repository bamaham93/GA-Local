from django.contrib import admin

from .models import LeadTime, Manufacturer


@admin.register(Manufacturer)
class ManufacturerAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "code",
        "category",
        "active",
        "shipping_days",
        "next_order_date",
        "order_interval_amount",
        "order_interval_unit",
        "logistics_location",
        "is_map_ready",
        "description",
    ]
    list_filter = ["active"]
    search_fields = ["name", "code", "city", "state", "postal_code"]
    fieldsets = [
        (None, {"fields": ["name", "code", "category", "description"]}),
        (
            "Vendor lifecycle",
            {
                "fields": ["active"],
                "description": (
                    "Inactive vendors are hidden from new item entry and public lead-time "
                    "and vendor-link views. Historical records and imports are retained."
                ),
            },
        ),
        (
            "Lead Time Calculator",
            {
                "fields": [
                    "shipping_days",
                    "next_order_date",
                    ("order_interval_amount", "order_interval_unit"),
                ],
                "description": (
                    "Leave the order schedule blank when orders can be placed any day. "
                    "For a regular vendor cycle, enter the next actual order date and "
                    "its repeating interval. Shipping days are calendar days."
                ),
            },
        ),
        (
            "Logistics Flow Map",
            {
                "fields": [
                    "street_address",
                    ("city", "state", "postal_code"),
                    ("latitude", "longitude"),
                ],
                "description": "Coordinates may be approximate; they anchor this vendor on the Logistics Flow Map.",
            },
        ),
    ]

    @admin.display(boolean=True, description="Mapped")
    def is_map_ready(self, obj):
        return obj.is_map_ready


@admin.register(LeadTime)
class LeadTimeAdmin(admin.ModelAdmin):
    list_display = ["manufacturer", "product_line", "leadtime_units", "lead_time"]
    list_filter = ["manufacturer"]
