"""Add categories, copy everyone CrossCut already emails, and lay out two emails.

Nothing is removed and nothing is turned on. The older lists keep running the older
emails. Someone on several lists becomes one person. Only the two load lists say what
someone does, so everyone else waits to be put in a category.
"""

from django.db import migrations

CATEGORIES = [
    ("sales", "Sales"),
    ("marketing", "Marketing"),
    ("transport", "Transport/Operations"),
    ("back-office", "Back Office"),
    ("shop", "Shop"),
]
LIST_CATEGORY = {
    "load-order": "shop",
    "load-ordered": "transport",
    "load-ordered-optional": "transport",
}
SOURCE_LENGTH = 200


def seed(apps, schema_editor):
    Category = apps.get_model("notifications", "PersonCategory")
    for position, (slug, name) in enumerate(CATEGORIES, 1):
        Category.objects.get_or_create(
            slug=slug, defaults={"name": name, "position": position * 10}
        )
    copy_people(apps)
    add_emails(apps)


def copy_people(apps):
    Person = apps.get_model("notifications", "Person")
    Category = apps.get_model("notifications", "PersonCategory")
    by_slug = {item.slug: item for item in Category.objects.all()}
    people = {p.email.lower(): p for p in Person.objects.exclude(email="")}

    def add(email, name, source, active=True, category=None):
        email, name = (email or "").strip(), (name or "").strip()
        if not email:
            return
        person = people.get(email.lower())
        if person is None:
            person = Person.objects.create(
                email=email,
                name=name or email.split("@")[0],
                active=active,
                source=source[:SOURCE_LENGTH],
            )
            people[email.lower()] = person
        else:
            if source not in person.source:
                person.source = f"{person.source}; {source}".strip("; ")[:SOURCE_LENGTH]
            if name and person.name == person.email.split("@")[0]:
                person.name = name
            person.active = person.active or active
            person.save()
        if category:
            person.categories.add(by_slug[category])

    for member in apps.get_model(
        "notifications", "RecipientListMember"
    ).objects.select_related("recipient_list"):
        group = member.recipient_list
        add(
            member.email,
            member.name,
            group.name,
            member.active,
            LIST_CATEGORY.get(group.slug),
        )
    for old in apps.get_model("inventory", "SetTagEmailRecipient").objects.all():
        add(old.email, old.name, "Set Tag emails")
    for old in apps.get_model("digest", "DigestRecipient").objects.select_related(
        "user"
    ):
        email = old.email or (old.user.email if old.user_id else "")
        add(email, old.name, "Store digest", old.active)

    # Drivers have only a name. Join one to a person when exactly one name matches.
    for driver in apps.get_model("inventory", "TruckLoadDriver").objects.all():
        if Person.objects.filter(driver=driver).exists():
            continue
        name = driver.display_name.strip()
        matches = list(Person.objects.filter(name__iexact=name, driver=None))
        if len(matches) == 1:
            person = matches[0]
        else:
            person = Person(name=name, active=driver.active)
        person.driver = driver
        person.source = f"{person.source}; Truck drivers".strip("; ")[:SOURCE_LENGTH]
        person.save()


ORDER_SECTIONS = [
    # (kind, part, heading, text, only for these categories)
    (
        "text",
        "",
        "",
        "Here is our order for Load {{load_number}}: {{shed_count}}. "
        "The buildsheets are attached as one PDF.",
        (),
    ),
    ("part", "order_note", "Note", "", ()),
    ("part", "shed_list", "Sheds", "", ()),
    ("part", "extra_items", "Extra load items", "", ("transport",)),
    ("text", "", "", "Planned pickup: {{pickup_date}}", ()),
    (
        "text",
        "",
        "",
        "Shop: please reply to confirm you received this.",
        ("shop", "back-office"),
    ),
    ("part", "buildsheets", "", "", ()),
    ("part", "loading_brief", "", "", ("transport",)),
]
BRIEF_SECTIONS = [
    (
        "text",
        "",
        "",
        "Here is the Loading Brief for Load {{load_number}}.\n\n"
        "Pickup: {{pickup_date}}\nDriver: {{driver}}",
        (),
    ),
    ("part", "shed_list", "Sheds", "", ()),
    ("part", "extra_items", "Extra load items", "", ()),
    ("part", "loading_brief", "", "", ()),
]


def add_emails(apps):
    Template = apps.get_model("notifications", "EmailTemplate")
    Section = apps.get_model("notifications", "EmailSection")
    Category = apps.get_model("notifications", "PersonCategory")
    by_slug = {item.slug: item for item in Category.objects.all()}
    for event, name, subject, audience, sections in (
        (
            "load_order",
            "Load order",
            "Green Acres shed order, Load {{load_number}}",
            ("shop", "back-office", "transport"),
            ORDER_SECTIONS,
        ),
        (
            "loading_brief",
            "Loading Brief",
            "Loading Brief: Load {{load_number}}, pickup {{pickup_date}}",
            (),
            BRIEF_SECTIONS,
        ),
    ):
        if Template.objects.filter(event_type=event).exists():
            continue
        template = Template.objects.create(
            name=name, event_type=event, subject=subject, enabled=False
        )
        template.categories.set(by_slug[slug] for slug in audience)
        for position, (kind, part, heading, text, only) in enumerate(sections):
            section = Section.objects.create(
                template=template,
                position=position,
                kind=kind,
                part=part,
                heading=heading,
                text=text,
                everyone=not only,
            )
            section.categories.set(by_slug[slug] for slug in only)


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0006_people_and_built_emails"),
        ("inventory", "0109_loading_brief_event"),
        ("digest", "0002_store_digest_schedule"),
    ]

    # Undoing 0006 drops the tables, so there is nothing to undo here.
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
