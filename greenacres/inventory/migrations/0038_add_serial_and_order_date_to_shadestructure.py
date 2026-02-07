# Generated manually on 2026-02-07

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0034_add_high_traffic_indexes"),
        ("inventory", "0036_rename_shape_add_structure_style"),
    ]

    operations = [
        migrations.AddField(
            model_name="shadestructure",
            name="serial",
            field=models.CharField(blank=True, db_index=True, max_length=10),
        ),
        migrations.AddField(
            model_name="shadestructure",
            name="order_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="shadestructure",
            name="load",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="shade_structures",
                to="inventory.truckload",
            ),
        ),
        migrations.AddIndex(
            model_name="shadestructure",
            index=models.Index(fields=["serial"], name="inventory_s_serial_3f4e5d_idx"),
        ),
        migrations.AddIndex(
            model_name="shadestructure",
            index=models.Index(fields=["order_date"], name="inventory_s_order_d_6a7b8c_idx"),
        ),
    ]
