from django.contrib import admin

from .models import (
    CategoryRevenue,
    MonthlyRevenue,
    Store,
    TimeCardBatch,
    TimeCardEmployee,
    TimeCardEntry,
)


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "code",
        "is_logistics_hub",
        "default_logistics_hub",
        "is_map_ready",
        "stock_shed_target",
        "active",
    ]
    list_filter = ["active", "is_logistics_hub"]
    search_fields = ["name", "code", "city", "state", "postal_code"]
    prepopulated_fields = {"code": ("name",)}

    @admin.display(boolean=True, description="Mapped")
    def is_map_ready(self, obj):
        return obj.is_map_ready


@admin.register(MonthlyRevenue)
class MonthlyRevenueAdmin(admin.ModelAdmin):
    list_display = ["store", "year", "annual_total", "updated_at"]
    list_filter = ["store", "year"]
    search_fields = ["store__name", "store__code", "year"]


@admin.register(CategoryRevenue)
class CategoryRevenueAdmin(admin.ModelAdmin):
    list_display = ["store", "year", "month", "category", "amount", "updated_at"]
    list_filter = ["store", "year", "month", "category"]
    search_fields = ["store__name", "store__code", "category"]


@admin.register(TimeCardEmployee)
class TimeCardEmployeeAdmin(admin.ModelAdmin):
    list_display = ["name", "employee_code", "active", "updated_at"]
    list_filter = ["active"]
    search_fields = ["name", "employee_code"]


class TimeCardEntryInline(admin.TabularInline):
    model = TimeCardEntry
    extra = 0


@admin.register(TimeCardBatch)
class TimeCardBatchAdmin(admin.ModelAdmin):
    list_display = ["__str__", "created_at", "created_by", "entry_count"]
    search_fields = ["source_filename"]
    inlines = [TimeCardEntryInline]

    @admin.display(description="Rows")
    def entry_count(self, obj):
        return obj.entries.count()
