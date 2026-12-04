from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0077_operationalemailattempt")]

    operations = [
        migrations.AlterField(
            model_name="operationalemailattempt",
            name="recipient",
            field=models.CharField(blank=True, max_length=500),
        ),
    ]
