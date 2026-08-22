from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0075_truckload_order_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="truckload",
            name="ordered",
            field=models.BooleanField(default=False),
        ),
    ]
