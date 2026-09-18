from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0081_shedoptionassignment_color"),
    ]

    operations = [
        migrations.AddField(
            model_name="shedoptionassignment",
            name="window_grid_color",
            field=models.CharField(
                blank=True,
                choices=[("Whi", "White"), ("Brown", "Brown"), ("Black", "Black")],
                default="",
                max_length=10,
                verbose_name="Grid color",
            ),
        ),
    ]
