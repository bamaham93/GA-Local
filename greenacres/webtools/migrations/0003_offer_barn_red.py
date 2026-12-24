from django.db import migrations

BARN_RED = "paint:BRed"
SHADE = "#6e1f22"  # the Barn Red already shown for garage doors


def offer_barn_red(apps, schema_editor):
    """Saved color settings would otherwise keep Barn Red off the siding list."""
    catalog = (
        apps.get_model("webtools", "DesignerColorCatalog").objects.filter(pk=1).first()
    )
    if catalog is None or not isinstance(catalog.colors, list):
        return
    rows = [row for row in catalog.colors if isinstance(row, dict)]
    row = next((row for row in rows if row.get("id") == BARN_RED), None)
    if row is None:
        # An older list, matched by name. It has no material settings to correct.
        if any(
            str(row.get("name", "")).strip().casefold() == "barn red"
            and row.get("hex")
            and not row.get("id")
            for row in rows
        ):
            return
        row = {"id": BARN_RED}
        catalog.colors.append(row)
    if "paint" not in (row.get("siding_materials") or []):
        row["siding_materials"] = [*(row.get("siding_materials") or []), "paint"]
    if isinstance(row.get("use"), dict) and row["use"].get("siding") == "off":
        row["use"]["siding"] = "all"
    if not row.get("hex"):
        row["hex"] = SHADE
    catalog.save()


class Migration(migrations.Migration):
    dependencies = [("webtools", "0002_designercolorcatalog")]
    operations = [migrations.RunPython(offer_barn_red, migrations.RunPython.noop)]
