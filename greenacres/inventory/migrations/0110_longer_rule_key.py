from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0109_loading_brief_event")]

    operations = [
        migrations.AlterField(
            model_name="notificationdelivery",
            name="rule_key",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Notification rule that sent this. Blank for channels without rules.",
                max_length=255,
            ),
        ),
    ]
