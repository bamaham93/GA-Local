from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("webtools", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="DesignerColorCatalog",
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
                ("colors", models.JSONField(default=list)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
