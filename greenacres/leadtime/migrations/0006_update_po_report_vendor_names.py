from django.db import migrations


VENDOR_NAME_UPDATES = {
    "BERGAR": "Berlin Gardens",
    "COLROA": "Colonial Road",
    "WINVAL": "Windy Valley",
}


def update_vendor_names(apps, schema_editor):
    Manufacturer = apps.get_model("leadtime", "Manufacturer")
    for code, name in VENDOR_NAME_UPDATES.items():
        Manufacturer.objects.filter(code=code).update(name=name)


def reverse_vendor_names(apps, schema_editor):
    Manufacturer = apps.get_model("leadtime", "Manufacturer")
    Manufacturer.objects.filter(code="COLROA").update(name="Leisure Lawns")
    Manufacturer.objects.filter(code="WINVAL").update(name="Finch")


class Migration(migrations.Migration):
    dependencies = [
        ("leadtime", "0005_alter_leadtime_manufacturer_remove_leadtime_vendor"),
    ]

    operations = [
        migrations.RunPython(update_vendor_names, reverse_code=reverse_vendor_names),
    ]
