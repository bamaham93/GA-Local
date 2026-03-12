"""
Data migration: mark all ShedOption records whose name contains "door" or
"window" (case-insensitive) as locatable on the floorplan editor, and fill in
sensible default dimensions when they are not already set.

Default dimensions (adjustable in the admin afterwards):
  • Anything containing "door"   → 3 ft wide, 0.5 ft deep
  • Anything containing "window" → 2 ft wide, 0.5 ft deep
  • Options matching both        → door dimensions take precedence (3 ft wide)
"""

from django.db import migrations, models


def mark_doors_and_windows_locatable(apps, schema_editor):
    ShedOption = apps.get_model("inventory", "ShedOption")

    # Process each matching option exactly once, prioritising "door" dimensions
    # for options that contain both keywords.
    for opt in ShedOption.objects.filter(
        models.Q(name__icontains="door") | models.Q(name__icontains="window")
    ):
        name_lower = opt.name.lower()
        is_door = "door" in name_lower
        default_width = 3.0 if is_door else 2.0

        changed = False
        if not opt.is_locatable:
            opt.is_locatable = True
            changed = True
        if opt.floorplan_width_ft is None:
            opt.floorplan_width_ft = default_width
            changed = True
        if opt.floorplan_depth_ft is None:
            opt.floorplan_depth_ft = 0.5
            changed = True
        if changed:
            opt.save()


def reverse_mark_doors_and_windows_locatable(apps, schema_editor):
    # Not reversible in a meaningful way – we leave the data as-is.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0051_floorplan_placement"),
    ]

    operations = [
        migrations.RunPython(
            mark_doors_and_windows_locatable,
            reverse_mark_doors_and_windows_locatable,
        ),
    ]
