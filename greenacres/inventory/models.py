# file: inventory/models.py (patched)
from django.contrib.auth.models import User
from django.db import models


class TruckLoad(models.Model):
    year = models.IntegerField()
    load_number = models.IntegerField()
    pickup_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.year} Load #{self.load_number}"

    def __repr__(self):
        return f"{self.year}-{self.load_number}"

    class Meta:
        # Keep lists deterministic and aligned with UI expectations
        ordering = ["-year", "-load_number"]
        # Enforce integrity at the DB level
        constraints = [
            # 1) Unique per year
            models.UniqueConstraint(
                fields=["year", "load_number"],
                name="uniq_truckload_year_number",
            ),
            # 2) If received is set, pickup must be set and pickup <= received
            models.CheckConstraint(
                name="chk_received_after_pickup",
                check=(
                    models.Q(received_date__isnull=True)
                    | (
                        models.Q(pickup_date__isnull=False)
                        & models.Q(pickup_date__lte=models.F("received_date"))
                    )
                ),
            ),
        ]

class Shed(models.Model):
    width_dict = {'6': 6, '8': 8, '10': 10, '12': 12, '14': 14, '20': 20, '24': 24}
    length_dict = {'6': 6, '8': 8, '10': 10, '12': 12, '14': 14, '16': 16, '18': 18, '20': 20, '24': 24,
                   '28': 28, '30': 30, '32': 32, '34': 34, '36': 36}
    color_choices = {"IrOre": "Iron Ore", "BuSla": " Burnished Slate", "BRed": "Barn Red", "Blue": "Blue",
                     "Brown": "Brown", "Avoc": "Avocado", "BSkin": "Buckskin", "TGree": "Turf Green", "Clay": "Clay",
                     "LGray": "Light Gray", "SStne": "Sandstone", "DGray": "Dawn Gray", "NWhi": "Navajo White",
                     "Black": "Black", "Whi": "White", "beig": "Beige", "Khaki": "Khaki", "aivory": "Antique Ivory",
                     "pwheat": "Prairie Wheat", "clinen": "Classic Linen", "slate": "Slate", "hgray": "Heritatge Gray",
                     "sblue": "Slate Blue", "sgreen": "Sage Green"}
    roofing_choices = {"DBla": "Dual Black", 'DBro': 'Dual Brown', 'CGray': 'Charcoal Gray', 'DGray': 'Dual Gray',
                       'Gree': 'Green', 'WWood': 'Weather Wood', 'Cedar': 'Cedar', 'dwood': 'Drift Wood',
                       'mbla': 'Metal - Black', 'mbro': 'Metal - Bronze', 'msblu': 'Metal - Slate Blue',
                       'mgblu': 'Metal - Gallery Blue', 'mdblu': 'Metal - Dark Blue', 'mbeig': 'Metal - Beige',
                       'mgalv': 'Metal - Double-Dipped Galvanized', 'mgalvu': 'Metal - Galvalume',
                       'mgal': 'Metal - G-90 Galvanized', 'mbwhi': 'Metal - Bright White', 'mtan': 'Metal - Tan',
                       'mbowhi': 'Metal - Bone White', 'msred': 'Metal - Scarlet Red', 'mcred': 'Metal - Colonial Red',
                       'mbred': 'Metal - Barn Red', 'mls': 'Metal - Light Stone', 'mpg': 'Metal - Patina Green',
                       'mfg': 'Metal - Forest Green', 'meg': 'Metal - Evergreen', 'mag': 'Metal - Avocado Green',
                       'mpgre': 'Metal - Pewter Gray', 'mchar': 'Metal - Charcoal', 'magray': 'Metal - Ash Gray',
                       'mgold': 'Metal - Gold', 'mcp': 'Metal - Copper Penny', 'mcla': 'Metal - Clay',
                       'mburg': 'Metal - Burgundy', 'mbrow': 'Metal - Brown', }
    style_dict = {'M': 'Monterey', 'CC': 'Cape Cod', 'AFram': 'A-Frame', 'Class': 'Classic', 'Prov': 'Provincial',
                  'Quak': 'Quaker', 'DBarn': 'Dutch Barn', 'MBarn': 'Mini Barn', 'AGar': 'A-Frame Garage',
                  'CGar': 'Cape Cod Garage', 'DBGar': 'Dutch Barn Garage', 'DWGar': 'Double-Wide Garage',
                  'stu': 'Studio'}
    status_dict = {'wl': 'Wish List', 'toord': 'To Order', 'ordd': 'Ordered', 'inv': 'Inventory', 'sold': 'Sold'}
    siding_choices = {'v': 'Vinyl', 'p': 'Painted'}
    door_location_choices = {'gable': 'Gable', 'side': 'Side', 'both': 'Both'}

    serial = models.CharField(max_length=10)
    customer_code = models.CharField(null=True, blank=True, max_length=10)
    width = models.CharField(max_length=5, choices=width_dict)
    length = models.CharField(max_length=5, choices=length_dict)
    style = models.CharField(max_length=10, choices=style_dict)
    ned = models.BooleanField(default=False, name="NED")
    siding_painted = models.BooleanField(default=True)
    siding_color = models.CharField(max_length=10, choices=color_choices)
    trim_color = models.CharField(max_length=10, choices=color_choices)
    shutter_color = models.CharField(max_length=10, choices=color_choices, blank=True, null=True)
    door_color = models.CharField(max_length=10, choices=color_choices, blank=True, null=True)
    roofing_color = models.CharField(max_length=10, choices=roofing_choices)
    door_location = models.CharField(max_length=10, choices=door_location_choices, blank=True, null=True)
    status = models.CharField(max_length=10, choices=status_dict)
    # CHANGED: avoid cascading shed deletes when deleting a TruckLoad
    load = models.ForeignKey(
        TruckLoad,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    notes = models.TextField(null=True, blank=True)
    order_date = models.DateField(blank=True, null=True)
    pickup_date = models.DateField(blank=True, null=True)

    # Review system
    reviewed_by_1 = models.ForeignKey(User, null=True, blank=True, related_name="shed_review_1",
                                      on_delete=models.SET_NULL)
    reviewed_at_1 = models.DateTimeField(null=True, blank=True, editable=False)

    reviewed_by_2 = models.ForeignKey(User, null=True, blank=True, related_name="shed_review_2",
                                      on_delete=models.SET_NULL)
    reviewed_at_2 = models.DateTimeField(null=True, blank=True, editable=False)
    planner_assigned_deck = models.CharField(
        max_length=5,
        choices=[("top", "Top"), ("lower", "Lower")],
        blank=True,
        null=True,
        help_text="Manual override for load planning"
    )

    @property
    def reviewer_1_initials(self):
        if self.reviewed_by_1:
            name = self.reviewed_by_1.get_full_name() or self.reviewed_by_1.username
            return ''.join([part[0].upper() for part in name.split() if part])
        return ""

    @property
    def reviewer_2_initials(self):
        if self.reviewed_by_2:
            name = self.reviewed_by_2.get_full_name() or self.reviewed_by_2.username
            return ''.join([part[0].upper() for part in name.split() if part])
        return ""

    def is_fully_reviewed(self):
        return self.reviewed_by_1 and self.reviewed_by_2

    def __str__(self):
        return f"{self.serial}"

    def display_abbreviation(self):
        _styles = {
            "M": "M",
            "CC": "CC",
            "AFram": "AF",
            "Class": "C",
            "Prov": "P",
            "Quak": "Q",
            "DBarn": "DHB",
            "DBGar": "DHBG",
            "MBarn": "MB",
            "AGar": "AFG",
            "CGar": "CCG",
            "DWGar": "DWG",
            "stu": "S"
        }
        return f"{_styles[self.style]}"


class ShedStatusLog(models.Model):
    shed = models.ForeignKey(Shed, on_delete=models.CASCADE)
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    old_status = models.CharField(max_length=10, choices=Shed._meta.get_field('status').choices)
    new_status = models.CharField(max_length=10, choices=Shed._meta.get_field('status').choices)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.shed} changed from {self.old_status} to {self.new_status} by {self.changed_by} on {self.timestamp}"


# file: inventory/tests/test_constraints.py
