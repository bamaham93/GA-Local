from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0047_checklist_assignment_and_variant_refresh"),
    ]

    operations = [
        migrations.AddField(
            model_name="shed",
            name="lp_smart_siding",
            field=models.BooleanField(default=False),
        ),
    ]
