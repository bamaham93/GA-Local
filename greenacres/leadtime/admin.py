from django.contrib import admin
from .models import LeadTime  # Replace with your actual model

@admin.register(LeadTime)
class LeadTimeAdmin(admin.ModelAdmin):
    """
    """
    list_display = ['vendor', 'product_line', 'leadtime_units', 'lead_time']