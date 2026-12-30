from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0108_custom_paint_identification")]

    operations = [
        migrations.AlterField(
            model_name="notificationdelivery",
            name="event_type",
            field=models.CharField(
                choices=[
                    ("shed_sold", "Shed sold"),
                    ("load_received", "Load received"),
                    ("set_tag_sold", "Set Tag / Set Invoice sold"),
                    ("load_ordered", "Load ordered"),
                    ("load_order", "Order sent to shed manufacturer"),
                    ("loading_brief", "Loading Brief for a driver"),
                ],
                max_length=32,
            ),
        ),
    ]
