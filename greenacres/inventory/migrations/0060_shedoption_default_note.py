from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0059_backfill_store"),
    ]

    operations = [
        migrations.AddField(
            model_name="shedoption",
            name="default_note",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Optional default note that pre-fills when this option is selected on a shed.",
                max_length=200,
            ),
        ),
    ]
