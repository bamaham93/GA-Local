from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0092_merge_shed_prices_set_tag_audit")]

    operations = [
        migrations.AddField(
            model_name="settagitem",
            name="website_regular_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                editable=False,
                max_digits=10,
                null=True,
                verbose_name="Website retail price",
            ),
        ),
        migrations.AddField(
            model_name="settagitem",
            name="website_sale_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                editable=False,
                max_digits=10,
                null=True,
                verbose_name="Website sale price",
            ),
        ),
        migrations.AddField(
            model_name="settagitem",
            name="website_price_checked_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
    ]
