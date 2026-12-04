from django.db import migrations, models
import django.db.models.deletion


PRICE_FIELDS = (
    "furniture_no_setup",
    "furniture_with_setup",
    "wide_6_8",
    "wide_10_12",
    "wide_14",
    "bos",
    "gazebo",
    "pavilion",
    "double_delivery",
    "playset_with_setup",
    "mule_delivery",
)


def create_price_groups(apps, schema_editor):
    DeliveryPriceGroup = apps.get_model("pos", "DeliveryPriceGroup")
    ZipDeliveryRate = apps.get_model("pos", "ZipDeliveryRate")
    groups = {}

    for rate in ZipDeliveryRate.objects.order_by("zip_code"):
        values = {field: getattr(rate, field) for field in PRICE_FIELDS}
        key = tuple(values[field] for field in PRICE_FIELDS)
        group = groups.get(key)
        if group is None:
            group = DeliveryPriceGroup.objects.create(
                name=f"Group {len(groups) + 1}", **values
            )
            groups[key] = group
        rate.delivery_price_group = group
        rate.save(update_fields=["delivery_price_group"])


def restore_zip_prices(apps, schema_editor):
    ZipDeliveryRate = apps.get_model("pos", "ZipDeliveryRate")

    for rate in ZipDeliveryRate.objects.select_related("delivery_price_group"):
        group = rate.delivery_price_group
        for field in PRICE_FIELDS:
            setattr(rate, field, getattr(group, field))
        rate.save(update_fields=PRICE_FIELDS)


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0001_zip_delivery_rate"),
    ]

    operations = [
        migrations.CreateModel(
            name="DeliveryPriceGroup",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("furniture_no_setup", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Furniture - No Setup")),
                ("furniture_with_setup", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Furniture - w/ Setup")),
                ("wide_6_8", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="6-8 Wide Delivery")),
                ("wide_10_12", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="10-12 Wide Delivery")),
                ("wide_14", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="14 Wide Delivery")),
                ("bos", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="BOS")),
                ("gazebo", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Gazebo Delivery")),
                ("pavilion", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Pavilion Delivery")),
                ("double_delivery", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Double Delivery")),
                ("playset_with_setup", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Playset Delivery with Setup")),
                ("mule_delivery", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Mule Delivery")),
            ],
            options={
                "verbose_name": "Delivery price group",
                "verbose_name_plural": "Delivery price groups",
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="zipdeliveryrate",
            name="delivery_price_group",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="zip_delivery_rates",
                to="pos.deliverypricegroup",
                verbose_name="delivery price group",
            ),
        ),
        migrations.RunPython(create_price_groups, restore_zip_prices),
        migrations.AlterField(
            model_name="zipdeliveryrate",
            name="delivery_price_group",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="zip_delivery_rates",
                to="pos.deliverypricegroup",
                verbose_name="delivery price group",
            ),
        ),
        migrations.RemoveField(model_name="zipdeliveryrate", name="furniture_no_setup"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="furniture_with_setup"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="wide_6_8"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="wide_10_12"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="wide_14"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="bos"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="gazebo"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="pavilion"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="double_delivery"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="playset_with_setup"),
        migrations.RemoveField(model_name="zipdeliveryrate", name="mule_delivery"),
        migrations.AlterModelOptions(
            name="zipdeliveryrate",
            options={
                "ordering": ["zip_code"],
                "verbose_name": "Delivery ZIP",
                "verbose_name_plural": "Delivery ZIPs",
            },
        ),
    ]
