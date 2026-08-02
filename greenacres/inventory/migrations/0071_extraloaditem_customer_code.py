from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0070_notificationdelivery"),
    ]

    operations = [
        migrations.AddField(
            model_name="extraloaditem",
            name="customer_code",
            field=models.CharField(blank=True, db_index=True, default="", max_length=30),
            preserve_default=False,
        ),
    ]
