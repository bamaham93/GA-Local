from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("pos", "0003_merge_delivery_prices_and_site_prep"),
    ]

    operations = [
        migrations.RenameField(
            model_name="sitepreptype",
            old_name="material_price_per_cubic_yard",
            new_name="material_price_per_ton",
        ),
    ]
