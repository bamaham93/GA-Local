# Make manufacturer non-null and remove old vendor field

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("leadtime", "0004_data_seed_manufacturers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="leadtime",
            name="manufacturer",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lead_times",
                to="leadtime.manufacturer",
            ),
        ),
        migrations.RemoveField(
            model_name="leadtime",
            name="vendor",
        ),
    ]
