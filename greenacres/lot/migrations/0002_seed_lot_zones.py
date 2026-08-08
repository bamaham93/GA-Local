from django.db import migrations

INITIAL_LOT_ZONES = [
    {"name": "South Roadside", "sort_order": 10},
    {"name": "North Roadside", "sort_order": 20},
    {"name": "South Fenceline", "sort_order": 30},
    {"name": "North Fenceline", "sort_order": 40},
    {"name": "Front Display", "sort_order": 50},
    {"name": "Office Side", "sort_order": 60},
    {"name": "Delivery Staging", "sort_order": 70},
    {"name": "Customer Pickup", "sort_order": 80},
    {"name": "Clearance Row", "sort_order": 90},
    {"name": "Overflow", "sort_order": 100},
    {"name": "Furniture Display", "sort_order": 110},
    {"name": "Pergola Display", "sort_order": 120},
]


def seed_zones(apps, schema_editor):
    LotZone = apps.get_model("lot", "LotZone")
    for zone in INITIAL_LOT_ZONES:
        LotZone.objects.get_or_create(
            name=zone["name"],
            defaults={"sort_order": zone["sort_order"]},
        )


def remove_zones(apps, schema_editor):
    LotZone = apps.get_model("lot", "LotZone")
    LotZone.objects.filter(name__in=[z["name"] for z in INITIAL_LOT_ZONES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("lot", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_zones, remove_zones),
    ]
