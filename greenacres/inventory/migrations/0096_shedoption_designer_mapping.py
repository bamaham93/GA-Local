from decimal import Decimal

from django.db import migrations, models
from inventory.designer_option_mapping import designer_mapping_choices

# The missing catalog features approved for this release. None have an
# invented EBMS code. Historical migrations must not change as the Designer
# choices evolve, so freeze the rows here.
SEED_ROWS = [
    ("garage", "9 × 7 Standard Garage Door", 9),
    (
        "single.fiberglass.standard.slab",
        "3 Ft Single Door — Fiberglass, 6-Panel, Slab",
        3,
    ),
    (
        "single.fiberglass.standard.ph80",
        "3 Ft Single Door — Fiberglass, 6-Panel, Pre-Hung 80 In",
        3,
    ),
    ("single.fiberglass.4lite.slab", "3 Ft Single Door — Fiberglass, 4-Lite, Slab", 3),
    (
        "single.fiberglass.4lite.ph76",
        "3 Ft Single Door — Fiberglass, 4-Lite, Pre-Hung 76 In",
        3,
    ),
    (
        "single.fiberglass.4lite.ph80",
        "3 Ft Single Door — Fiberglass, 4-Lite, Pre-Hung 80 In",
        3,
    ),
    ("single.fiberglass.6lite.slab", "3 Ft Single Door — Fiberglass, 6-Lite, Slab", 3),
    (
        "single.fiberglass.6lite.ph76",
        "3 Ft Single Door — Fiberglass, 6-Lite, Pre-Hung 76 In",
        3,
    ),
    (
        "single.fiberglass.6lite.ph80",
        "3 Ft Single Door — Fiberglass, 6-Lite, Pre-Hung 80 In",
        3,
    ),
    ("single.fiberglass.9lite.slab", "3 Ft Single Door — Fiberglass, 9-Lite, Slab", 3),
    (
        "single.fiberglass.9lite.ph76",
        "3 Ft Single Door — Fiberglass, 9-Lite, Pre-Hung 76 In",
        3,
    ),
    (
        "single.fiberglass.9lite.ph80",
        "3 Ft Single Door — Fiberglass, 9-Lite, Pre-Hung 80 In",
        3,
    ),
    (
        "single.fiberglass.11lite.slab",
        "3 Ft Single Door — Fiberglass, 11-Lite, Slab",
        3,
    ),
    (
        "single.fiberglass.11lite.ph76",
        "3 Ft Single Door — Fiberglass, 11-Lite, Pre-Hung 76 In",
        3,
    ),
    (
        "single.fiberglass.11lite.ph80",
        "3 Ft Single Door — Fiberglass, 11-Lite, Pre-Hung 80 In",
        3,
    ),
    (
        "single.fiberglass.15lite.slab",
        "3 Ft Single Door — Fiberglass, 15-Lite, Slab",
        3,
    ),
    (
        "single.fiberglass.15lite.ph76",
        "3 Ft Single Door — Fiberglass, 15-Lite, Pre-Hung 76 In",
        3,
    ),
    (
        "single.fiberglass.15lite.ph80",
        "3 Ft Single Door — Fiberglass, 15-Lite, Pre-Hung 80 In",
        3,
    ),
    (
        "double5.fiberglass.standard.slab",
        "5 Ft Double Door — Fiberglass, 6-Panel, Slab",
        5,
    ),
    ("double5.fiberglass.4lite.slab", "5 Ft Double Door — Fiberglass, 4-Lite, Slab", 5),
    ("double5.fiberglass.6lite.slab", "5 Ft Double Door — Fiberglass, 6-Lite, Slab", 5),
    ("double5.fiberglass.9lite.slab", "5 Ft Double Door — Fiberglass, 9-Lite, Slab", 5),
    (
        "double5.fiberglass.11lite.slab",
        "5 Ft Double Door — Fiberglass, 11-Lite, Slab",
        5,
    ),
    (
        "double6.fiberglass.standard.slab",
        "6 Ft Double Door — Fiberglass, 6-Panel, Slab",
        6,
    ),
    ("double6.fiberglass.4lite.slab", "6 Ft Double Door — Fiberglass, 4-Lite, Slab", 6),
    (
        "double6.fiberglass.4lite.ph80",
        "6 Ft Double Door — Fiberglass, 4-Lite, Pre-Hung 80 In",
        6,
    ),
    ("double6.fiberglass.6lite.slab", "6 Ft Double Door — Fiberglass, 6-Lite, Slab", 6),
    (
        "double6.fiberglass.6lite.ph80",
        "6 Ft Double Door — Fiberglass, 6-Lite, Pre-Hung 80 In",
        6,
    ),
    ("double6.fiberglass.9lite.slab", "6 Ft Double Door — Fiberglass, 9-Lite, Slab", 6),
    (
        "double6.fiberglass.9lite.ph80",
        "6 Ft Double Door — Fiberglass, 9-Lite, Pre-Hung 80 In",
        6,
    ),
    (
        "double6.fiberglass.11lite.slab",
        "6 Ft Double Door — Fiberglass, 11-Lite, Slab",
        6,
    ),
    (
        "double6.fiberglass.11lite.ph80",
        "6 Ft Double Door — Fiberglass, 11-Lite, Pre-Hung 80 In",
        6,
    ),
    (
        "double6.fiberglass.15lite.slab",
        "6 Ft Double Door — Fiberglass, 15-Lite, Slab",
        6,
    ),
    (
        "double6.fiberglass.15lite.ph80",
        "6 Ft Double Door — Fiberglass, 15-Lite, Pre-Hung 80 In",
        6,
    ),
    ("porch", "Front Porch", None),
    ("cupola_copper", "Copper Cupola Roof", None),
    ("garage_homestead", "Garage Door, Homestead Style", None),
    ("garage_long_panel", "Garage Door, Long Panels", None),
    ("garage_window_plain", "Garage Door, Plain Windows", None),
    ("garage_window_cascade", "Garage Door, Cascade Windows", None),
    ("garage_window_colonial", "Garage Door, Colonial Windows", None),
    ("garage_window_sunburst", "Garage Door, Sunburst Windows", None),
    ("garage_window_waterton", "Garage Door, Waterton Windows", None),
    ("garage_window_wyndbridge", "Garage Door, Wyndbridge Windows", None),
    ("garage_window_somerton", "Garage Door, Somerton Windows", None),
    ("garage_window_stockton", "Garage Door, Stockton Windows", None),
    ("garage_window_stockbridge", "Garage Door, Stockbridge Windows", None),
    ("garage_window_cathedral", "Garage Door, Cathedral Windows", None),
    ("garage_window_sherwood", "Garage Door, Sherwood Windows", None),
    ("garage_color_almond", "Garage Door, Almond Color", None),
    ("garage_color_brown", "Garage Door, Brown Color", None),
    ("garage_color_sandstone", "Garage Door, Sandstone Color", None),
    ("garage_color_barnred", "Garage Door, Barn Red Color", None),
    ("garage_color_black", "Garage Door, Black Color", None),
    ("garage_color_darkgray", "Garage Door, Dark Gray Color", None),
    ("garage_color_lightgray", "Garage Door, Light Gray Color", None),
    ("garage_color_green", "Garage Door, Green Color", None),
]


def seed_missing_options(apps, schema_editor):
    option_model = apps.get_model("inventory", "ShedOption")
    options = option_model.objects.using(schema_editor.connection.alias)

    for key, name, width in SEED_ROWS:
        if options.filter(designer_mapping=key).exists():
            continue
        existing = options.filter(name__iexact=name).first()
        if existing:
            # Reuse a manually maintained equivalent record, retaining its
            # name, code, note, buildsheet key and dimensions.
            if not existing.designer_mapping:
                options.filter(pk=existing.pk).update(designer_mapping=key)
            continue
        options.create(
            name=name,
            code=None,
            designer_mapping=key,
            is_locatable=width is not None,
            floorplan_width_ft=Decimal(width) if width is not None else None,
            floorplan_depth_ft=Decimal("0.50") if width is not None else None,
        )

    # Correct only the reported malformed code; don't overwrite a separately
    # edited catalog entry or create duplicate SOP14 products.
    if not options.filter(code__iexact="SOP14").exists():
        options.filter(
            name__iexact="Partition - 14' Wide",
            code__iexact="Partition - 14' Wide",
        ).update(code="SOP14")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0095_trailer_profile")]

    operations = [
        migrations.AddField(
            model_name="shedoption",
            name="designer_mapping",
            field=models.CharField(
                blank=True,
                choices=designer_mapping_choices,
                default="",
                help_text=(
                    "Designer feature represented by this catalog product. Automatic uses "
                    "verified EBMS codes and exact aliases. Choose a feature to override, "
                    "or mark it not a Designer feature."
                ),
                max_length=64,
            ),
        ),
        migrations.RunPython(seed_missing_options, migrations.RunPython.noop),
    ]
