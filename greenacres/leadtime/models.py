from django.db import models


class LeadTime(models.Model):
    vendor_choices = {
        "COULAN": "Country Lane",
        "BERGAR": "Berlin Gardens",
        "LANSTR": "Lantz Structures",
        "COLROA": "Leisure Lawns",
        "KINCAS": "King Casual",
        "WINVAL": "Finch",
    }

    time_unit_choices = {
        "days": "Days",
        "wks": "Weeks",
        "months": "Months",
    }
    vendor = models.CharField(max_length=10, choices=vendor_choices)
    product_line = models.CharField(max_length=50)
    leadtime_units = models.CharField(max_length=10, choices=time_unit_choices)
    lead_time = models.CharField(max_length=15)

    def __str__(self):
        """
        :return:
        """
        return f"{self.vendor} {self.product_line} Lead Time"
