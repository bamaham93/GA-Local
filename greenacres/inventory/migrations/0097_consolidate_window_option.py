"""Consolidate the confirmed 24x26 typo into the 24x36 EBMS product."""

import logging

from django.db import migrations, models
from django.db.models import F
from inventory.designer_option_mapping import designer_mapping_choices

logger = logging.getLogger(__name__)


def consolidate_window_option(apps, schema_editor):
    alias = schema_editor.connection.alias
    options = apps.get_model("inventory", "ShedOption").objects.using(alias)
    assignments = apps.get_model("inventory", "ShedOptionAssignment").objects.using(
        alias
    )
    placements = apps.get_model("inventory", "FloorplanPlacement").objects.using(alias)

    typo = options.filter(code__iexact="SOW2436", name__iexact="Window: 24x26").first()
    if not typo:
        return
    canonical = options.filter(
        code__iexact="SOW2436", name__iexact="Window: 24x36"
    ).first()
    if not canonical:
        # The correct name may already exist on an independently coded row.
        if not options.filter(name__iexact="Window: 24x36").exists():
            options.filter(pk=typo.pk).update(name="Window: 24x36", code="SOW2436")
            return
        logger.warning(
            "SOW2436: correct window name already has a different code; review option %s",
            typo.pk,
        )
        return

    # Keep the canonical catalog metadata; fill any fields it is missing.
    metadata = {}
    for field in (
        "default_note",
        "buildsheet_element_key",
        "floorplan_width_ft",
        "floorplan_depth_ft",
    ):
        if not getattr(canonical, field) and getattr(typo, field):
            metadata[field] = getattr(typo, field)
    if typo.is_locatable and not canonical.is_locatable:
        metadata["is_locatable"] = True
    if metadata:
        options.filter(pk=canonical.pk).update(**metadata)

    for source in list(assignments.filter(option_id=typo.pk)):
        target = assignments.filter(
            shed_id=source.shed_id, option_id=canonical.pk
        ).first()
        if not target:
            # Keep the assignment ID and all its placements.
            assignments.filter(pk=source.pk).update(option_id=canonical.pk)
            continue
        combined = {}
        conflict = False
        for field in ("color", "window_grid_color"):
            left, right = getattr(target, field), getattr(source, field)
            if left and right and left != right:
                conflict = True
            combined[field] = left or right
        combined["note"] = " / ".join(
            dict.fromkeys(filter(None, (target.note, source.note)))
        )
        if len(combined["note"]) > 200:
            conflict = True
        # Invalid legacy positions cannot safely be reindexed.
        if (
            placements.filter(
                option_assignment_id=source.pk, placement_index__gt=source.quantity
            ).exists()
            or placements.filter(
                option_assignment_id=target.pk, placement_index__gt=target.quantity
            ).exists()
            or placements.filter(
                option_assignment_id__in=[source.pk, target.pk], placement_index=0
            ).exists()
        ):
            conflict = True
        if conflict:
            logger.warning(
                "SOW2436: preserving conflicting window assignment %s on shed %s for review",
                source.pk,
                source.shed_id,
            )
            continue
        placements.filter(option_assignment_id=source.pk).update(
            option_assignment_id=target.pk,
            placement_index=F("placement_index") + target.quantity,
        )
        assignments.filter(pk=target.pk).update(
            quantity=target.quantity + source.quantity, **combined
        )
        assignments.filter(pk=source.pk).delete()

    if assignments.filter(option_id=typo.pk).exists():
        # Do not destroy per-shed metadata that cannot fit in a single assignment.
        # Remove the duplicate EBMS identity but keep the record available for review.
        options.filter(pk=typo.pk).update(code=None, designer_mapping="unmapped")
    else:
        options.filter(pk=typo.pk).delete()


class Migration(migrations.Migration):
    dependencies = [("inventory", "0096_shedoption_designer_mapping")]

    operations = [
        migrations.AlterField(
            model_name="shedoption",
            name="designer_mapping",
            field=models.CharField(
                blank=True,
                choices=designer_mapping_choices,
                default="",
                help_text=(
                    "Verified EBMS codes take precedence. Choose a feature for "
                    "a product without a recognized code, or mark it not a Designer feature."
                ),
                max_length=64,
            ),
        ),
        migrations.RunPython(consolidate_window_option, migrations.RunPython.noop),
    ]
