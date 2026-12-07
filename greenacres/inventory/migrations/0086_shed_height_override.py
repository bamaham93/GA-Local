from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        (
            "inventory",
            "0085_merge_0084_shed_sale_type_0084_truckload_item_configs",
            "0084_truckload_item_configs",
        )
    ]

    operations = [
        migrations.AddField(
            model_name="shed",
            name="overall_height_override_inches",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                help_text=(
                    "Exact overall height for this shed, including all selected options."
                ),
            ),
        ),
        migrations.AddField(
            model_name="shed",
            name="height_override_note",
            field=models.CharField(blank=True, default="", max_length=240),
        ),
    ]
