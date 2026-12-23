"""Add catalog peak heights by width. Never overwrite a height someone edited.

A style is skipped when its default no longer matches the original seed, or when
the width already has a height. Values are feet.inches, as the model stores them.
"""

from decimal import Decimal

from django.db import migrations

ORIGINAL_DEFAULTS = {
    "AFram": "9.30",
    "CC": "10.30",
    "Class": "10.11",
    "DBarn": "10.60",
    "M": "10.30",
    "MBarn": "8.00",
    "Prov": "10.30",
    "Quak": "10.10",
}
HEIGHTS = (
    ("AFram", "10", "9.03"),
    ("AFram", "12", "9.06"),
    ("AFram", "14", "9.06"),
    ("AFram", "6", "8.09"),
    ("AFram", "8", "8.09"),
    ("CC", "10", "10.03"),
    ("CC", "12", "10.09"),
    ("CC", "14", "10.09"),
    ("CC", "6", "9.08"),
    ("CC", "8", "9.08"),
    ("Class", "10", "10.11"),
    ("Class", "12", "11.02"),
    ("Class", "14", "11.02"),
    ("Class", "6", "10.04"),
    ("Class", "8", "10.04"),
    ("DBarn", "10", "10.06"),
    ("DBarn", "12", "10.09"),
    ("DBarn", "14", "10.09"),
    ("DBarn", "6", "10.00"),
    ("DBarn", "8", "10.00"),
    ("M", "10", "10.03"),
    ("M", "12", "10.09"),
    ("M", "14", "10.09"),
    ("M", "6", "9.08"),
    ("M", "8", "9.08"),
    ("MBarn", "10", "8.00"),
    ("MBarn", "12", "8.03"),
    ("MBarn", "14", "8.03"),
    ("MBarn", "6", "7.06"),
    ("MBarn", "8", "7.06"),
    ("Prov", "10", "10.03"),
    ("Prov", "12", "10.09"),
    ("Prov", "14", "10.09"),
    ("Prov", "6", "9.08"),
    ("Prov", "8", "9.08"),
    ("Quak", "10", "10.01"),
    ("Quak", "6", "9.06"),
    ("Quak", "8", "9.06"),
)


def add_heights(apps, schema_editor):
    Profile = apps.get_model("inventory", "ShedHeightProfile")
    unedited = {
        style
        for style, height in Profile.objects.filter(width__isnull=True).values_list(
            "style", "base_height_ft"
        )
        if ORIGINAL_DEFAULTS.get(style) and Decimal(ORIGINAL_DEFAULTS[style]) == height
    }
    for style, width, height in HEIGHTS:
        if style in unedited:
            Profile.objects.get_or_create(
                style=style, width=width, defaults={"base_height_ft": height}
            )


def remove_heights(apps, schema_editor):
    """Remove only rows that still hold the value added here."""
    Profile = apps.get_model("inventory", "ShedHeightProfile")
    for style, width, height in HEIGHTS:
        Profile.objects.filter(
            style=style, width=width, base_height_ft=Decimal(height)
        ).delete()


class Migration(migrations.Migration):
    dependencies = [("inventory", "0104_order_verification")]

    operations = [migrations.RunPython(add_heights, remove_heights)]
