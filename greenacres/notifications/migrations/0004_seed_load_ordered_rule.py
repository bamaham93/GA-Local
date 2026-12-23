"""Create the load-ordered rule with empty recipient lists.

Nothing is sent until an administrator adds addresses, and even then only when
staff press Send on the preview page.
"""

from django.db import migrations

SLUG = "load-ordered"


def create_rule(apps, schema_editor):
    RecipientList = apps.get_model("notifications", "RecipientList")
    Rule = apps.get_model("notifications", "NotificationRule")
    always, _ = RecipientList.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Load ordered: always send to",
            "description": "Included every time staff send a load-ordered email.",
        },
    )
    optional, _ = RecipientList.objects.get_or_create(
        slug=f"{SLUG}-optional",
        defaults={
            "name": "Load ordered: optional recipients",
            "description": "Offered as unchecked choices on the preview page.",
        },
    )
    Rule.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Load ordered: driver summary",
            "event_type": "load_ordered",
            "template_key": "load_ordered.driver",
            "recipient_list": always,
            "optional_recipient_list": optional,
            "enabled": True,
        },
    )


def remove_rule(apps, schema_editor):
    apps.get_model("notifications", "NotificationRule").objects.filter(
        slug=SLUG
    ).delete()
    apps.get_model("notifications", "RecipientList").objects.filter(
        slug__in=[SLUG, f"{SLUG}-optional"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0003_seed_sold_shed_rule"),
        ("inventory", "0103_load_ordered_event"),
    ]

    operations = [migrations.RunPython(create_rule, remove_rule)]
