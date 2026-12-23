"""Cupolas ship unmounted, so stop adding 6 inches for one. Other values are kept."""

from django.db import migrations


def stop_counting_cupolas(apps, schema_editor):
    LoadRule = apps.get_model("delivery", "LoadRule")
    for rule in LoadRule.objects.filter(slug="shed-height-limit"):
        if (rule.config or {}).get("cupola_add_inches") == 6:
            rule.config = {**rule.config, "cupola_add_inches": 0}
            rule.save(update_fields=["config"])


class Migration(migrations.Migration):
    dependencies = [("delivery", "0005_logisticslanestop")]

    operations = [
        migrations.RunPython(stop_counting_cupolas, migrations.RunPython.noop)
    ]
