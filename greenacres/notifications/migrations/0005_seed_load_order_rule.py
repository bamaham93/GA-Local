"""Create the shed order rule, turned off, with empty recipient lists.

It writes to someone outside the company, so an administrator adds the address and
turns it on. Even then it sends only when staff press Order this load.
"""

from django.db import migrations

SLUG = "load-order"


def create_rule(apps, schema_editor):
    RecipientList = apps.get_model("notifications", "RecipientList")
    Rule = apps.get_model("notifications", "NotificationRule")
    always, _ = RecipientList.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Shed orders: always send to",
            "description": "The shop that builds the sheds, and anyone always copied.",
        },
    )
    optional, _ = RecipientList.objects.get_or_create(
        slug=f"{SLUG}-optional",
        defaults={
            "name": "Shed orders: optional recipients",
            "description": "Offered as unchecked choices when ordering a load.",
        },
    )
    Rule.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Order to shed manufacturer",
            "event_type": "load_order",
            "template_key": "load_order.manufacturer",
            "recipient_list": always,
            "optional_recipient_list": optional,
            "enabled": False,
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
        ("notifications", "0004_seed_load_ordered_rule"),
        ("inventory", "0107_load_release"),
    ]

    operations = [migrations.RunPython(create_rule, remove_rule)]
