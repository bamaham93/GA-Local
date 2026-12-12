from django.core.validators import URLValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0089_designer_creation_inventory_signature")]

    operations = [
        migrations.AddField(
            model_name="settagitem",
            name="product_url",
            field=models.URLField(
                "Product page link",
                blank=True,
                validators=[URLValidator(schemes=["http", "https"])],
            ),
        ),
        migrations.AddField(
            model_name="settagitem",
            name="photos_url",
            field=models.URLField(
                "Google Drive photos link",
                blank=True,
                validators=[URLValidator(schemes=["http", "https"])],
            ),
        ),
    ]
