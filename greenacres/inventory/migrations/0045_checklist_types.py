from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0044_checklists"),
    ]

    operations = [
        migrations.AddField(
            model_name="checklisttemplate",
            name="checklist_type",
            field=models.CharField(
                db_index=True,
                default="default",
                help_text="Checklist workflow variant key (e.g. default, premium, warranty).",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="extraloaditem",
            name="checklist_type",
            field=models.CharField(
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this extra load item.",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="shadestructure",
            name="checklist_type",
            field=models.CharField(
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this shade structure.",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="shed",
            name="checklist_type",
            field=models.CharField(
                db_index=True,
                default="default",
                help_text="Checklist workflow variant for this shed.",
                max_length=50,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="checklisttemplate",
            name="uniq_active_checklist_template_per_category",
        ),
        migrations.AddConstraint(
            model_name="checklisttemplate",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("target_type", "category_key", "checklist_type"),
                name="uniq_active_checklist_template_per_category",
            ),
        ),
    ]
