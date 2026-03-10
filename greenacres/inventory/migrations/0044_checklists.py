from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contenttypes", "0002_remove_content_type_name"),
        ("inventory", "0043_make_extra_load_item_dimensions_optional"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="extraloaditem",
            name="category",
            field=models.CharField(
                choices=[
                    ("furniture", "Furniture"),
                    ("shade_component", "Shade Component"),
                    ("misc", "Misc"),
                ],
                db_index=True,
                default="furniture",
                max_length=32,
            ),
        ),
        migrations.CreateModel(
            name="ChecklistTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                (
                    "target_type",
                    models.CharField(
                        choices=[
                            ("shed", "Shed"),
                            ("shade_structure", "Shade Structure"),
                            ("extra_load_item", "Extra Load Item"),
                        ],
                        db_index=True,
                        max_length=32,
                    ),
                ),
                (
                    "category_key",
                    models.CharField(
                        db_index=True,
                        help_text="Category/style key. Example: Shed style value or extra item category value.",
                        max_length=50,
                    ),
                ),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "ordering": ["target_type", "category_key", "name"],
            },
        ),
        migrations.CreateModel(
            name="ChecklistTemplateItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("label", models.CharField(max_length=200)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "template",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="inventory.checklisttemplate"),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.CreateModel(
            name="ChecklistItemState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("object_id", models.PositiveIntegerField()),
                ("is_completed", models.BooleanField(default=False)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "completed_by",
                    models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL),
                ),
                ("content_type", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="contenttypes.contenttype")),
                (
                    "template_item",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="states", to="inventory.checklisttemplateitem"),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="checklistitemstate",
            index=models.Index(fields=["content_type", "object_id"], name="inventory_ch_content_a08f12_idx"),
        ),
        migrations.AddIndex(
            model_name="checklistitemstate",
            index=models.Index(fields=["is_completed"], name="inventory_ch_is_comp_78093f_idx"),
        ),
        migrations.AddConstraint(
            model_name="checklisttemplate",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("target_type", "category_key"),
                name="uniq_active_checklist_template_per_category",
            ),
        ),
        migrations.AlterUniqueTogether(
            name="checklistitemstate",
            unique_together={("template_item", "content_type", "object_id")},
        ),
    ]
