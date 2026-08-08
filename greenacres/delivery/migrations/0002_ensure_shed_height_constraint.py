from django.db import migrations


def ensure_shed_height_constraint(apps, schema_editor):
    LoadRule = apps.get_model("delivery", "LoadRule")
    LoadRule.objects.update_or_create(
        slug="shed-height-limit",
        defaults={
            "name": "Shed height limit",
            "description": "Block overheight sheds from being recommended for a load.",
            "rule_type": "height_constraint",
            "severity": "hard_fail",
            "enabled": True,
            "config": {"max_height": "14.0"},
        },
    )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("delivery", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(ensure_shed_height_constraint, noop),
    ]
