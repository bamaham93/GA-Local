from django.db import models


# Create your models here.

class TruckLoad(models.Model):
    """
    """
    year = models.IntegerField()
    load_number = models.IntegerField()

    def __str__(self):
        return f"{self.year}{self.load_number}"


class Shed(models.Model):
    """
    """
    width_dict = {'6': 6, '8': 8, '10': 10, '12': 12, '14': 14}
    length_dict = {'6': 6, '8': 8, '10': 10, '12': 12, '14': 14, '16': 16, '20': 20, '24': 24, '28': 28, '32': 32,
                   '36': 36}
    color_choices = {"IrOre": "Iron Ore"}
    roofing_choices = {"DBla": "Dual Black", 'DBro': 'Dual Brown', 'DWoo': 'Driftwood'}
    style_dict = {'M': 'Monterey', 'CC': 'Cape Cod'}
    status_dict = {'wl': 'Wish List', 'tl-r': 'Ready for Truck', 'tl-i': 'In Truck Load',
                   'tl-t': 'Truck Load - In Transit', 'inv': 'Inventory'}

    serial = models.CharField(max_length=10)
    width = models.CharField(max_length=5, choices=width_dict)
    length = models.CharField(max_length=5, choices=length_dict)
    siding_color = models.CharField(max_length=10, choices=color_choices)
    trim_color = models.CharField(max_length=10, choices=color_choices)
    roofing_color = models.CharField(max_length=10, choices=roofing_choices)
    style = models.CharField(max_length=10, choices=style_dict)
    status = models.CharField(max_length=10, choices=status_dict)
    load = models.ForeignKey(TruckLoad, on_delete=models.CASCADE, blank=True, null=True)

    def __str__(self):
        return f"{self.serial}"
