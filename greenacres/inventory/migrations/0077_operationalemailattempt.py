from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0076_truckload_ordered")]

    operations = [
        migrations.CreateModel(
            name="OperationalEmailAttempt",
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
                ("attempted_at", models.DateTimeField(auto_now_add=True)),
                ("log_label", models.CharField(max_length=120)),
                (
                    "status",
                    models.CharField(
                        choices=[("sent", "Sent"), ("failed", "Failed")],
                        max_length=16,
                    ),
                ),
                ("subject", models.CharField(max_length=255)),
                ("from_email", models.EmailField(blank=True, max_length=254)),
                ("recipient", models.EmailField(blank=True, max_length=254)),
                ("smtp_username", models.EmailField(blank=True, max_length=254)),
                ("sent_count", models.PositiveSmallIntegerField(default=0)),
                ("error", models.CharField(blank=True, max_length=500)),
                ("error_type", models.CharField(blank=True, max_length=120)),
                ("smtp_code", models.CharField(blank=True, max_length=20)),
                ("smtp_error", models.CharField(blank=True, max_length=500)),
                ("details", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "ordering": ["-attempted_at"],
                "indexes": [
                    models.Index(
                        fields=["status", "attempted_at"],
                        name="inventory_o_status_8ed8df_idx",
                    ),
                    models.Index(
                        fields=["log_label", "attempted_at"],
                        name="inventory_o_log_lab_270a78_idx",
                    ),
                    models.Index(
                        fields=["recipient", "attempted_at"],
                        name="inventory_o_recipie_263f40_idx",
                    ),
                ],
            },
        ),
    ]
