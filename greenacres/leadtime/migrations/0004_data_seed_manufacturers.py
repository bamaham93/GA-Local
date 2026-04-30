# Data migration: seed Manufacturer rows from old vendor choices and link LeadTime rows

from django.db import migrations

VENDOR_DATA = [
    ("BERGAR", "Berlin Gardens", "Lead times for furniture and accessories."),
    ("COULAN", "Country Lane", "Lead times for gazebos, pavilions, and pergolas."),
    ("WINVAL", "Finch", "Lead times for poly furniture collections."),
    ("KINCAS", "King Casual", "Lead times for custom casual furniture."),
    ("LANSTR", "Lantz Structures", "Lead times for sheds and garages."),
    ("COLROA", "Leisure Lawns", "Lead times for poly furniture."),
]


def seed_manufacturers(apps, schema_editor):
    Manufacturer = apps.get_model("leadtime", "Manufacturer")
    LeadTime = apps.get_model("leadtime", "LeadTime")

    code_to_manufacturer = {}
    for code, name, description in VENDOR_DATA:
        mfr = Manufacturer.objects.create(code=code, name=name, description=description)
        code_to_manufacturer[code] = mfr

    for lt in LeadTime.objects.all():
        mfr = code_to_manufacturer.get(lt.vendor)
        if mfr:
            lt.manufacturer = mfr
            lt.save(update_fields=["manufacturer"])


def unseed_manufacturers(apps, schema_editor):
    Manufacturer = apps.get_model("leadtime", "Manufacturer")
    LeadTime = apps.get_model("leadtime", "LeadTime")

    for lt in LeadTime.objects.select_related("manufacturer").all():
        if lt.manufacturer:
            lt.vendor = lt.manufacturer.code
            lt.save(update_fields=["vendor"])

    Manufacturer.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("leadtime", "0003_manufacturer_leadtime_manufacturer"),
    ]

    operations = [
        migrations.RunPython(seed_manufacturers, reverse_code=unseed_manufacturers),
    ]
