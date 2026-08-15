from django.db import migrations, models


def seed_jacob_recipient(apps, schema_editor):
    SoldShedEmailRecipient = apps.get_model("inventory", "SoldShedEmailRecipient")
    SoldShedEmailRecipient.objects.get_or_create(
        email="Jacob@greenacres.info",
        defaults={"name": "Jacob"},
    )


def remove_jacob_recipient(apps, schema_editor):
    SoldShedEmailRecipient = apps.get_model("inventory", "SoldShedEmailRecipient")
    SoldShedEmailRecipient.objects.filter(email="Jacob@greenacres.info").delete()


class Migration(migrations.Migration):
    dependencies = [("inventory", "0071_extraloaditem_customer_code")]

    operations = [
        migrations.CreateModel(
            name="SoldShedEmailRecipient",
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
                ("email", models.EmailField(max_length=254, unique=True)),
                ("name", models.CharField(blank=True, max_length=120)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Sold Shed Email Recipient",
                "verbose_name_plural": "Sold Shed Email Recipients",
                "ordering": ["email"],
            },
        ),
        migrations.RunPython(seed_jacob_recipient, remove_jacob_recipient),
    ]
