from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0083_po_received_quantities")]

    operations = [
        migrations.AddField(
            model_name="shed",
            name="sale_type",
            field=models.CharField(
                choices=[
                    ("unknown", "Unknown"),
                    ("stock", "Stock sale"),
                    ("customer_order", "Customer order"),
                ],
                default="unknown",
                max_length=14,
            ),
        ),
    ]
