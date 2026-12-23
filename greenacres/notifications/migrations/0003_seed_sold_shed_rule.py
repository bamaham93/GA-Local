"""Move the sold-shed recipients into a shared recipient list.

Every configured address is copied. Addresses that differ only by letter case
become one, because they are one mailbox. The old table is left as it was so
that rolling back the code still finds its recipients.
"""

from django.db import migrations

SLUG = "sold-shed"


def copy_recipients(apps, schema_editor):
    RecipientList = apps.get_model("notifications", "RecipientList")
    Member = apps.get_model("notifications", "RecipientListMember")
    Rule = apps.get_model("notifications", "NotificationRule")
    Old = apps.get_model("inventory", "SoldShedEmailRecipient")

    recipient_list, _ = RecipientList.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Sold shed emails",
            "description": "Receives an email each time staff mark a shed sold.",
        },
    )
    seen = {
        email.lower()
        for email in recipient_list.members.values_list("email", flat=True)
    }
    for old in Old.objects.order_by("email"):
        email = old.email.strip()
        if email and email.lower() not in seen:
            seen.add(email.lower())
            Member.objects.create(
                recipient_list=recipient_list, email=email, name=old.name, active=True
            )
    # Enabled, because this email is already live. It replaces the hard-coded path.
    Rule.objects.get_or_create(
        slug=SLUG,
        defaults={
            "name": "Sold shed: internal notice",
            "event_type": "shed_sold",
            "template_key": "shed_sold.internal",
            "recipient_list": recipient_list,
            "enabled": True,
        },
    )


def remove_rule(apps, schema_editor):
    apps.get_model("notifications", "NotificationRule").objects.filter(
        slug=SLUG
    ).delete()
    apps.get_model("notifications", "RecipientList").objects.filter(slug=SLUG).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0002_recipient_lists_and_rules"),
        ("inventory", "0102_notification_delivery_rules"),
    ]

    operations = [migrations.RunPython(copy_recipients, remove_rule)]
