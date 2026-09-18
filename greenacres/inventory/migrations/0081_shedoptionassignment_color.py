from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0080_truckload_current_lane"),
    ]

    operations = [
        migrations.AddField(
            model_name="shedoptionassignment",
            name="color",
            field=models.CharField(
                blank=True,
                choices=[
                    ("IrOre", "Iron Ore"),
                    ("BuSla", " Burnished Slate"),
                    ("BRed", "Barn Red"),
                    ("Blue", "Blue"),
                    ("Brown", "Brown"),
                    ("Avoc", "Avocado"),
                    ("BSkin", "Buckskin"),
                    ("TGree", "Turf Green"),
                    ("Clay", "Clay"),
                    ("LGray", "Light Gray"),
                    ("SStne", "Sandstone"),
                    ("DGray", "Dawn Gray"),
                    ("NWhi", "Navajo White"),
                    ("Black", "Black"),
                    ("Whi", "White"),
                    ("beig", "Beige"),
                    ("Khaki", "Khaki"),
                    ("aivory", "Antique Ivory"),
                    ("pwheat", "Prairie Wheat"),
                    ("clinen", "Classic Linen"),
                    ("slate", "Slate"),
                    ("hgray", "Heritage Gray"),
                    ("sblue", "Slate Blue"),
                    ("sgreen", "Sage Green"),
                    ("custom", "Custom"),
                ],
                default="",
                help_text="Color for color-specific options such as Window Box.",
                max_length=10,
            ),
        ),
    ]
