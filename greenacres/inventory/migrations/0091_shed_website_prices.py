from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0090_set_tag_item_links")]

    operations = [
        migrations.AddField(
            model_name="shed",
            name="website_regular_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Retail price shown struck through on the website listing (or the only price when not on sale).",
                max_digits=10,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="shed",
            name="website_sale_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Sale price shown on the website listing; empty when the shed is not on sale.",
                max_digits=10,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="shed",
            name="website_price_checked_at",
            field=models.DateTimeField(
                blank=True,
                help_text="When the website prices were last read for this shed.",
                null=True,
            ),
        ),
    ]
