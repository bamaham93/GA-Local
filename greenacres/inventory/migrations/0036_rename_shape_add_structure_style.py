# Generated manually on 2026-02-05 22:35

from django.db import migrations, models


def migrate_shape_data(apps, schema_editor):
    """Copy old shape data to structure_style, set default shape."""
    ShadeStructure = apps.get_model("inventory", "ShadeStructure")
    for obj in ShadeStructure.objects.all():
        # Map old shape value to structure_style
        # LOUVERED (LOU) -> CUSTOM (CUST)
        if obj.shape == "LOU":
            obj.structure_style = "CUST"
        else:
            obj.structure_style = obj.shape
        # Set a default shape value (Rectangle)
        obj.shape_temp = "RECT"
        obj.save()


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0035_shadestructure_customer_code_and_more"),
    ]

    operations = [
        # Step 1: Add structure_style field (nullable initially)
        migrations.AddField(
            model_name="shadestructure",
            name="structure_style",
            field=models.CharField(blank=True, null=True, max_length=10, db_index=True),
        ),
        # Step 2: Add temporary shape field
        migrations.AddField(
            model_name="shadestructure",
            name="shape_temp",
            field=models.CharField(blank=True, null=True, max_length=10, db_index=True),
        ),
        # Step 3: Migrate data
        migrations.RunPython(migrate_shape_data, migrations.RunPython.noop),
        # Step 4: Remove old shape field
        migrations.RemoveField(
            model_name="shadestructure",
            name="shape",
        ),
        # Step 5: Rename shape_temp to shape
        migrations.RenameField(
            model_name="shadestructure",
            old_name="shape_temp",
            new_name="shape",
        ),
        # Step 6: Make structure_style non-nullable with choices
        migrations.AlterField(
            model_name="shadestructure",
            name="structure_style",
            field=models.CharField(
                choices=[
                    ("PAV", "Pavilion"),
                    ("PERG", "Pergola"),
                    ("GAZ", "Gazebo"),
                    ("CUST", "Custom"),
                ],
                db_index=True,
                max_length=10,
            ),
        ),
        # Step 7: Make shape non-nullable with new choices
        migrations.AlterField(
            model_name="shadestructure",
            name="shape",
            field=models.CharField(
                choices=[
                    ("DODEC", "Dodecagon"),
                    ("OCT", "Octagon"),
                    ("OVAL", "Oval"),
                    ("RECT", "Rectangle"),
                ],
                db_index=True,
                max_length=10,
            ),
        ),
        # Step 8: Add index for structure_style
        migrations.AddIndex(
            model_name="shadestructure",
            index=models.Index(
                fields=["structure_style"], name="inventory_s_structu_1a2b3c_idx"
            ),
        ),
    ]
