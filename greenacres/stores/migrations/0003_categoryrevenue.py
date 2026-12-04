from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("stores", "0002_monthlyrevenue"),
    ]

    operations = [
        migrations.CreateModel(
            name="CategoryRevenue",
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
                ("year", models.PositiveSmallIntegerField()),
                ("month", models.PositiveSmallIntegerField()),
                ("category", models.CharField(max_length=120)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "store",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="category_revenue",
                        to="stores.store",
                    ),
                ),
            ],
            options={
                "ordering": ["-year", "-month", "category"],
            },
        ),
        migrations.AddConstraint(
            model_name="categoryrevenue",
            constraint=models.UniqueConstraint(
                fields=("store", "year", "month", "category"),
                name="unique_category_revenue_store_month_category",
            ),
        ),
    ]
