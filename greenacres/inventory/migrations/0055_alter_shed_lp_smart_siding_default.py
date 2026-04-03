from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0054_add_classic_garage_style"),
    ]

    operations = [
        migrations.AlterField(
            model_name="shed",
            name="lp_smart_siding",
            field=models.BooleanField(default=True),
        ),
    ]
