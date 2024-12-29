from django.contrib import admin
from .models import Shed, TruckLoad


# Register your models here.
@admin.register(Shed)
class ShedAdmin(admin.ModelAdmin):
    """
    """
    list_display = ['serial', 'width', 'length', 'style', 'status']

@admin.register(TruckLoad)
class AdminTruckLoad(admin.ModelAdmin):
    """
    """
    list_display = ['year', 'load_number']
