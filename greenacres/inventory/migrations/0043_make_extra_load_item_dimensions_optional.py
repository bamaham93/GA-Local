from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0042_extraloaditem_shedshipmentpart"),
    ]

    operations = [
        migrations.AlterField(
            model_name="extraloaditem",
            name="length",
            field=models.CharField(blank=True, db_index=True, max_length=10),
        ),
        migrations.AlterField(
            model_name="extraloaditem",
            name="width",
            field=models.CharField(blank=True, db_index=True, max_length=10),
        ),
    ]
