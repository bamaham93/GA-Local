# Generated data migration: backfill existing inventory records to the initial store
from django.db import migrations


def backfill_store(apps, schema_editor):
    """Assign all existing store-owned objects to the initial 'Marietta' store."""
    Store = apps.get_model("stores", "Store")
    Shed = apps.get_model("inventory", "Shed")
    ShadeStructure = apps.get_model("inventory", "ShadeStructure")
    ExtraLoadItem = apps.get_model("inventory", "ExtraLoadItem")

    # Create (or fetch) the default store used before multi-store support
    default_store, _ = Store.objects.get_or_create(
        code="marietta",
        defaults={"name": "Marietta", "active": True},
    )

    # Assign every unscoped record to the default store
    Shed.objects.filter(store__isnull=True).update(store=default_store)
    ShadeStructure.objects.filter(store__isnull=True).update(store=default_store)
    ExtraLoadItem.objects.filter(store__isnull=True).update(store=default_store)


def reverse_backfill(apps, schema_editor):
    """No-op reverse: leave store assignments in place on rollback."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0058_add_store_fk_to_inventory_models"),
        ("stores", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(backfill_store, reverse_code=reverse_backfill),
    ]
