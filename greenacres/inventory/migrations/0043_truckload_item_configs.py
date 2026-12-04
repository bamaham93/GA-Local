# Generated migration

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0042_auto_fix_tables'),
    ]

    operations = [
        migrations.AddField(
            model_name='truckload',
            name='item_configs',
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Per-item load configuration (e.g., clamps_required). Format: {'shed_<id>': {'clamps_required': true}, ...}",
            ),
        ),
    ]
