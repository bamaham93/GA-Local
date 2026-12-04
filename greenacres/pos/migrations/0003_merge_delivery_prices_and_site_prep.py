from django.db import migrations


class Migration(migrations.Migration):
    """Join the independently introduced delivery-group and site-prep migrations."""

    dependencies = [
        ("pos", "0002_delivery_price_groups"),
        ("pos", "0002_sitepreptype_zipsiteprepsurcharge"),
    ]

    operations = []
