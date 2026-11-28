from collections import Counter
from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion


def seed_site_prep_zones(apps, schema_editor):
    ZipDeliveryRate = apps.get_model("pos", "ZipDeliveryRate")
    SitePrepType = apps.get_model("pos", "SitePrepType")
    ZipSitePrepSurcharge = apps.get_model("pos", "ZipSitePrepSurcharge")
    DeliveryGroupSitePrepSurcharge = apps.get_model(
        "pos", "DeliveryGroupSitePrepSurcharge"
    )

    database = schema_editor.connection.alias
    ZipDeliveryRate.objects.using(database).all().update(
        site_prep_price_group_id=models.F("delivery_price_group_id")
    )

    for group in apps.get_model("pos", "DeliveryPriceGroup").objects.using(database).all():
        rates = list(
            ZipDeliveryRate.objects.using(database).filter(
                site_prep_price_group_id=group.pk
            )
        )
        if not rates:
            continue
        existing = {
            (row.zip_delivery_rate_id, row.site_prep_type_id): row
            for row in ZipSitePrepSurcharge.objects.using(database).filter(
                zip_delivery_rate_id__in=[rate.pk for rate in rates]
            )
        }
        for prep_type in SitePrepType.objects.using(database).all():
            values = [
                existing[(rate.pk, prep_type.pk)].surcharge
                if (rate.pk, prep_type.pk) in existing
                else Decimal("0.00")
                for rate in rates
            ]
            counts = Counter(values)
            highest_count = max(counts.values())
            tied_values = [value for value, count in counts.items() if count == highest_count]
            default_surcharge = (
                Decimal("0.00") if Decimal("0.00") in tied_values else min(tied_values)
            )
            DeliveryGroupSitePrepSurcharge.objects.using(database).create(
                delivery_price_group_id=group.pk,
                site_prep_type_id=prep_type.pk,
                surcharge=default_surcharge,
            )
            for rate in rates:
                row = existing.get((rate.pk, prep_type.pk))
                if row:
                    row.is_override = row.surcharge != default_surcharge
                    row.save(using=database, update_fields=["is_override"])
                elif default_surcharge != Decimal("0.00"):
                    ZipSitePrepSurcharge.objects.using(database).create(
                        zip_delivery_rate_id=rate.pk,
                        site_prep_type_id=prep_type.pk,
                        surcharge=Decimal("0.00"),
                        is_override=True,
                    )


class Migration(migrations.Migration):
    dependencies = [
        (
            "pos",
            "0004_rename_material_price_per_cubic_yard_sitepreptype_material_price_per_ton",
        ),
    ]

    operations = [
        migrations.AddField(
            model_name="zipdeliveryrate",
            name="site_prep_price_group",
            field=models.ForeignKey(
                blank=True,
                help_text="Site-prep zone, managed independently from delivery pricing.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="site_prep_zip_delivery_rates",
                to="pos.deliverypricegroup",
                verbose_name="site-prep ZIP zone",
            ),
        ),
        migrations.AddField(
            model_name="zipsiteprepsurcharge",
            name="is_override",
            field=models.BooleanField(
                default=True,
                help_text="When selected, this ZIP amount supersedes its site-prep zone.",
            ),
        ),
        migrations.CreateModel(
            name="DeliveryGroupSitePrepSurcharge",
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
                (
                    "surcharge",
                    models.DecimalField(decimal_places=2, default="0.00", max_digits=8),
                ),
                (
                    "delivery_price_group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="site_prep_surcharges",
                        to="pos.deliverypricegroup",
                        verbose_name="site-prep ZIP zone",
                    ),
                ),
                (
                    "site_prep_type",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="zone_surcharges",
                        to="pos.sitepreptype",
                    ),
                ),
            ],
            options={
                "verbose_name": "Site-prep zone surcharge",
                "verbose_name_plural": "Site-prep zone surcharges",
                "ordering": ["delivery_price_group__name", "site_prep_type__name"],
            },
        ),
        migrations.AddConstraint(
            model_name="deliverygroupsiteprepsurcharge",
            constraint=models.UniqueConstraint(
                fields=("delivery_price_group", "site_prep_type"),
                name="unique_site_prep_surcharge_per_zone_and_type",
            ),
        ),
        migrations.RunPython(seed_site_prep_zones, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="zipdeliveryrate",
            name="site_prep_price_group",
            field=models.ForeignKey(
                help_text="Site-prep zone, managed independently from delivery pricing.",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="site_prep_zip_delivery_rates",
                to="pos.deliverypricegroup",
                verbose_name="site-prep ZIP zone",
            ),
        ),
    ]

