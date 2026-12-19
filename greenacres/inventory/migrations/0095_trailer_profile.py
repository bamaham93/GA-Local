from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0094_truckload_driver")]

    operations = [
        migrations.CreateModel(
            name="TrailerProfile",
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
                ("name", models.CharField(max_length=80, unique=True)),
                ("top_length_ft", models.DecimalField(decimal_places=2, max_digits=5)),
                (
                    "lower_length_ft",
                    models.DecimalField(decimal_places=2, max_digits=5),
                ),
                ("top_height_inches", models.PositiveSmallIntegerField()),
                ("lower_height_inches", models.PositiveSmallIntegerField()),
            ],
            options={
                "ordering": ["name"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("lower_height_inches__gt", 0),
                            ("lower_length_ft__gt", 0),
                            ("top_height_inches__gt", 0),
                            ("top_length_ft__gt", 0),
                        ),
                        name="positive_trailer_dimensions",
                    )
                ],
            },
        ),
    ]
