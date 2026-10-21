from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0082_shedoptionassignment_window_grid_color"),
    ]

    operations = [
        migrations.AddField(
            model_name="extraloaditem",
            name="received_quantity",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text=(
                    "Quantity reported as received on the PO. Received items are not "
                    "eligible for future load planning."
                ),
                max_digits=10,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="poshippingshedlink",
            name="received_quantity",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text=(
                    "Quantity reported as received on the PO. A linked shed with a "
                    "received quantity is not eligible for future load planning."
                ),
                max_digits=10,
                null=True,
            ),
        ),
    ]
