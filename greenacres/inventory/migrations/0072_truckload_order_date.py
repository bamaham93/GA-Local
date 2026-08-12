from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0071_extraloaditem_customer_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="truckload",
            name="order_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="truckload",
            index=models.Index(
                fields=["order_date"], name="inventory_t_order__20fa7b_idx"
            ),
        ),
    ]
