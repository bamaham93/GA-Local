from django.db import migrations


def seed_observed_logistics_lanes(apps, schema_editor):
    LogisticsLane = apps.get_model("delivery", "LogisticsLane")
    Manufacturer = apps.get_model("leadtime", "Manufacturer")
    Store = apps.get_model("stores", "Store")
    Shed = apps.get_model("inventory", "Shed")
    ShadeStructure = apps.get_model("inventory", "ShadeStructure")
    ExtraLoadItem = apps.get_model("inventory", "ExtraLoadItem")
    ShedShipmentPart = apps.get_model("inventory", "ShedShipmentPart")

    observed_pairs = set(
        Shed.objects.exclude(manufacturer_id=None)
        .exclude(store_id=None)
        .values_list("manufacturer_id", "store_id")
    )
    observed_pairs.update(
        ShadeStructure.objects.exclude(manufacturer_id=None)
        .exclude(store_id=None)
        .values_list("manufacturer_id", "store_id")
    )
    observed_pairs.update(
        ExtraLoadItem.objects.exclude(manufacturer_id=None)
        .exclude(store_id=None)
        .values_list("manufacturer_id", "store_id")
    )
    observed_pairs.update(
        ShedShipmentPart.objects.exclude(shed__manufacturer_id=None)
        .exclude(shed__store_id=None)
        .values_list("shed__manufacturer_id", "shed__store_id")
    )

    manufacturers = Manufacturer.objects.in_bulk(
        {manufacturer_id for manufacturer_id, _store_id in observed_pairs}
    )
    stores = Store.objects.select_related("default_logistics_hub").in_bulk(
        {store_id for _manufacturer_id, store_id in observed_pairs}
    )

    for manufacturer_id, store_id in observed_pairs:
        manufacturer = manufacturers.get(manufacturer_id)
        store = stores.get(store_id)
        if not manufacturer or not store:
            continue
        start_key = f"manufacturer:{manufacturer.id}"
        hub = store.default_logistics_hub
        if hub and hub.id != store.id:
            hub_key = f"store:{hub.id}"
            LogisticsLane.objects.get_or_create(
                start_location_key=start_key,
                end_location_key=hub_key,
                defaults={
                    "label": f"{manufacturer.name} to {hub.name}",
                    "sequence": 1,
                },
            )
            LogisticsLane.objects.get_or_create(
                start_location_key=hub_key,
                end_location_key=f"store:{store.id}",
                defaults={
                    "label": f"{hub.name} to {store.name}",
                    "sequence": 2,
                },
            )
        else:
            LogisticsLane.objects.get_or_create(
                start_location_key=start_key,
                end_location_key=f"store:{store.id}",
                defaults={
                    "label": f"{manufacturer.name} to {store.name}",
                    "sequence": 1,
                },
            )


class Migration(migrations.Migration):
    dependencies = [
        ("delivery", "0003_logisticslane"),
        ("inventory", "0080_truckload_current_lane"),
        ("leadtime", "0007_manufacturer_city_manufacturer_latitude_and_more"),
        ("stores", "0005_store_city_store_default_logistics_hub_and_more"),
    ]

    operations = [
        migrations.RunPython(
            seed_observed_logistics_lanes,
            migrations.RunPython.noop,
        )
    ]
