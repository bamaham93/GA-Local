from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0088_designer_creation"),
    ]

    operations = [
        migrations.AddField(
            model_name="designercreation",
            name="inventory_signature",
            field=models.CharField(blank=True, max_length=64),
        ),
    ]
