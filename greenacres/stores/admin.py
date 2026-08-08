from django.contrib import admin

from .models import CategoryRevenue, MonthlyRevenue, Store


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "stock_shed_target", "active"]
    list_filter = ["active"]
    search_fields = ["name", "code"]
    prepopulated_fields = {"code": ("name",)}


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
