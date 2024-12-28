from django.contrib import admin
from .models import Shed


# Register your models here.
@admin.register(Shed)
class ShedAdmin(admin.ModelAdmin):
    """
    """
