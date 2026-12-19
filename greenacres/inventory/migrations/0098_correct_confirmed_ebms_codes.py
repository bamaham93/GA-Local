"""Correct the remaining catalog code errors confirmed by Green Acres."""

import logging

from django.db import migrations

logger = logging.getLogger(__name__)

# Correct the 6 ft loft first so SOR6 is available for the 6 ft ramp.
CORRECTIONS = (
    ("6' Wide Loft", "SOR6", "SOL6"),
    ("6' Wide Loft, 2x4 Joists", "SOR6-2X4", "SOL6-2X4"),
    ("Ramp For 6' Door", "SOR5", "SOR6"),
    ("Country Dormer", "SOTD", "SOCD"),
)


def correct_confirmed_codes(apps, schema_editor):
    options = apps.get_model("inventory", "ShedOption").objects.using(
        schema_editor.connection.alias
    )
    for name, old, new in CORRECTIONS:
        option = options.filter(name__iexact=name, code__iexact=old).first()
        if not option:
            continue
        if options.filter(code__iexact=new).exclude(pk=option.pk).exists():
            logger.warning(
                "Cannot move Shed Option %s (%s) to %s: code already used. Review catalog.",
                option.pk,
                name,
                new,
            )
            continue
        options.filter(pk=option.pk).update(code=new)


class Migration(migrations.Migration):
    dependencies = [("inventory", "0097_consolidate_window_option")]

    operations = [
        migrations.RunPython(correct_confirmed_codes, migrations.RunPython.noop),
    ]
