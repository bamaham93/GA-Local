from django.db import models


class Manufacturer(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10, unique=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LeadTime(models.Model):
    time_unit_choices = {
        "days": "Days",
        "wks": "Weeks",
        "months": "Months",
    }
    manufacturer = models.ForeignKey(
        Manufacturer, on_delete=models.PROTECT, related_name="lead_times"
    )
    product_line = models.CharField(max_length=50)
    leadtime_units = models.CharField(max_length=10, choices=time_unit_choices)
    lead_time = models.CharField(max_length=15)

    def __str__(self):
        return f"{self.manufacturer} {self.product_line} Lead Time"
