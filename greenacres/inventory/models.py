from django.db import models


# Create your models here.
class Shed(models.Model):
    """
    """
    width_dict = {'6': 6, '8': 8, '10': 10, '12': 12, '14': 14}
    length_dict = {'6':6, '8':8, '10':10, '12':12, '14':14,'16':16, '20':20, '24':24, '28':28, '32':32, '36':36}
    color_choices = {"Iron Ore": "IrOre"}
    roofing_choices = {"Dual Black":"DBla", 'Dual Brown':'DBro', 'Driftwood':'DWoo'}
    serial = models.CharField(max_length=10)
    width = models.CharField(max_length=5, choices=width_dict)
    length = models.CharField(max_length=5, choices=length_dict)
    siding_color = models.CharField(max_length=10, choices=color_choices)
    trim_color = models.CharField(max_length=10, choices=color_choices)
    roofing_color = models.CharField(max_length=10, choices=roofing_choices)

    def __str__(self):
        return f"{self.serial}"
