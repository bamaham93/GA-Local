from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def remap_checklist_variants(apps, schema_editor):
    variant_map = {
        "default": "ordered_shed",
        "premium": "stock_shed",
        "warranty": "build_on_site",
        "ordered_shed": "ordered_shed",
        "stock_shed": "stock_shed",
        "build_on_site": "build_on_site",
        "clw_structure": "clw_structure",
    }

    def normalize(raw_value):
        if raw_value is None:
            return "ordered_shed"
        normalized = str(raw_value).strip().lower()
        return variant_map.get(normalized, "ordered_shed")

    models_to_update = [
        apps.get_model("inventory", "Shed"),
        apps.get_model("inventory", "ShadeStructure"),
        apps.get_model("inventory", "ExtraLoadItem"),
        apps.get_model("inventory", "ChecklistTemplate"),
    ]

    for model in models_to_update:
        for record in model.objects.all().only("id", "checklist_type"):
            mapped = normalize(record.checklist_type)
            if record.checklist_type != mapped:
                model.objects.filter(pk=record.pk).update(checklist_type=mapped)


class Migration(migrations.Migration):

    dependencies = [
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("inventory", "0046_normalize_checklist_variants"),
    ]

    operations = [
        migrations.RunPython(remap_checklist_variants, migrations.RunPython.noop),
        migrations.CreateModel(
            name="ChecklistTemplateAssignment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("object_id", models.PositiveIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("content_type", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="contenttypes.contenttype")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("template", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="assignments", to="inventory.checklisttemplate")),
            ],
            options={
                "unique_together": {("template", "content_type", "object_id")},
            },
        ),
        migrations.AddIndex(
            model_name="checklisttemplateassignment",
            index=models.Index(fields=["content_type", "object_id"], name="inventory_ch_content_33a325_idx"),
        ),
        migrations.AlterField(
            model_name="checklisttemplate",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("ordered_shed", "Ordered Shed"),
                    ("stock_shed", "Stock Shed"),
                    ("build_on_site", "Build On Site"),
                    ("clw_structure", "CLW Structure"),
                ],
                db_index=True,
                default="ordered_shed",
                help_text="Checklist workflow variant key (e.g. default, premium, warranty).",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="extraloaditem",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("ordered_shed", "Ordered Shed"),
                    ("stock_shed", "Stock Shed"),
                    ("build_on_site", "Build On Site"),
                    ("clw_structure", "CLW Structure"),
                ],
                db_index=True,
                default="ordered_shed",
                help_text="Checklist workflow variant for this extra load item.",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="shadestructure",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("ordered_shed", "Ordered Shed"),
                    ("stock_shed", "Stock Shed"),
                    ("build_on_site", "Build On Site"),
                    ("clw_structure", "CLW Structure"),
                ],
                db_index=True,
                default="ordered_shed",
                help_text="Checklist workflow variant for this shade structure.",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="shed",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("ordered_shed", "Ordered Shed"),
                    ("stock_shed", "Stock Shed"),
                    ("build_on_site", "Build On Site"),
                    ("clw_structure", "CLW Structure"),
                ],
                db_index=True,
                default="ordered_shed",
                help_text="Checklist workflow variant for this shed.",
                max_length=50,
            ),
        ),
    ]
