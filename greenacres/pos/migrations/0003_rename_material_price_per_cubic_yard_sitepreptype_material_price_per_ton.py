from django.db import migrations

class Migration(migrations.Migration):
    dependencies = [("pos", "0002_sitepreptype_zipsiteprepsurcharge")]

    operations = [
        migrations.RenameField(
            model_name="sitepreptype",
            old_name="material_price_per_cubic_yard",
            new_name="material_price_per_ton",
        ),
    ]
