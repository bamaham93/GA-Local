import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0090_set_tag_item_links")]
    operations = [
        migrations.AddField(
            model_name="settagcollection",
            name="highlight_color",
            field=models.CharField(
                blank=True,
                max_length=7,
                help_text="Optional sale highlight; clear for no tint.",
                validators=[
                    django.core.validators.RegexValidator(
                        r"\A#[0-9a-fA-F]{6}\Z",
                        "Use a six-digit hex color, e.g. #4B8B3B.",
                    )
                ],
            ),
        ),
        migrations.AddField(
            model_name="settagitem",
            name="additional_collections",
            field=models.ManyToManyField(
                blank=True,
                related_name="additional_items",
                to="inventory.settagcollection",
                verbose_name="Additional sale collections",
            ),
        ),
    ]
