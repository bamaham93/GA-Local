import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0093_set_tag_item_website_prices")]

    operations = [
        migrations.CreateModel(
            name="TruckLoadDriver",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("display_name", models.CharField(max_length=120)),
                ("active", models.BooleanField(default=True)),
            ],
            options={"ordering": ["display_name", "pk"]},
        ),
        migrations.AddField(
            model_name="truckload",
            name="driver",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="loads",
                to="inventory.truckloaddriver",
            ),
        ),
    ]
