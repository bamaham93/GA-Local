from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0041_add_contained_in_shed_field"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExtraLoadItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("serial", models.CharField(blank=True, db_index=True, max_length=30)),
                ("width", models.CharField(db_index=True, max_length=10)),
                ("length", models.CharField(db_index=True, max_length=10)),
                ("notes", models.TextField(blank=True, null=True)),
                ("load", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="extra_load_items", to="inventory.truckload")),
            ],
        ),
        migrations.CreateModel(
            name="ShedShipmentPart",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("part_name", models.CharField(blank=True, max_length=50)),
                ("width", models.CharField(db_index=True, max_length=10)),
                ("length", models.CharField(db_index=True, max_length=10)),
                ("load", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="shed_shipment_parts", to="inventory.truckload")),
                ("shed", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="shipment_parts", to="inventory.shed")),
            ],
        ),
        migrations.AddField(
            model_name="shedshipmentpart",
            name="contained_in_sheds",
            field=models.ManyToManyField(blank=True, help_text="Sheds that contain this part during shipping", related_name="contained_shed_parts", to="inventory.shed"),
        ),
        migrations.AddField(
            model_name="extraloaditem",
            name="contained_in_sheds",
            field=models.ManyToManyField(blank=True, help_text="Sheds that contain all/part of this load item during shipping", related_name="contained_extra_items", to="inventory.shed"),
        ),
    ]
