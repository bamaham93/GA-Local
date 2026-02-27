from django.db import migrations, models


def normalize_checklist_variants(apps, schema_editor):
    valid_variants = {"default", "premium", "warranty"}
    variant_aliases = {
        "": "default",
        "def": "default",
        "default": "default",
        "standard": "default",
        "std": "default",
        "prem": "premium",
        "premium": "premium",
        "warranty": "warranty",
        "war": "warranty",
    }

    def normalize(raw_value):
        if raw_value is None:
            return "default"
        normalized = str(raw_value).strip().lower()
        mapped = variant_aliases.get(normalized, normalized)
        if mapped not in valid_variants:
            return "default"
        return mapped

    models_to_update = [
        apps.get_model("inventory", "Shed"),
        apps.get_model("inventory", "ShadeStructure"),
        apps.get_model("inventory", "ExtraLoadItem"),
        apps.get_model("inventory", "ChecklistTemplate"),
    ]

    for model in models_to_update:
        for record in model.objects.all().only("id", "checklist_type"):
            normalized = normalize(record.checklist_type)
            if record.checklist_type != normalized:
                model.objects.filter(pk=record.pk).update(checklist_type=normalized)


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0045_checklist_types"),
    ]

    operations = [
        migrations.RunPython(normalize_checklist_variants, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="checklisttemplate",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("default", "Default"),
                    ("premium", "Premium"),
                    ("warranty", "Warranty"),
                ],
                db_index=True,
                default="default",
                help_text="Checklist workflow variant key (e.g. default, premium, warranty).",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="extraloaditem",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("default", "Default"),
                    ("premium", "Premium"),
                    ("warranty", "Warranty"),
                ],
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this extra load item.",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="shadestructure",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("default", "Default"),
                    ("premium", "Premium"),
                    ("warranty", "Warranty"),
                ],
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this shade structure.",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="shed",
            name="checklist_type",
            field=models.CharField(
                choices=[
                    ("default", "Default"),
                    ("premium", "Premium"),
                    ("warranty", "Warranty"),
                ],
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this shed.",
                max_length=50,
            ),
        ),
    ]
