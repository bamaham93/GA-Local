"""The email builder, people and categories (issue #590). In-memory mailbox only."""

import json
from importlib import import_module

from cryptography.fernet import Fernet
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group as AuthGroup
from django.core import mail
from django.http import QueryDict
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import SetTagEmailRecipient, Shed, TruckLoad, TruckLoadDriver
from notifications.compose import (
    ComposeError,
    OneOff,
    enabled_templates,
    groups_for,
    parse_one_offs,
    render_message,
    rule_key,
    send_for_event,
    template_spec,
)
from notifications.events import Event
from notifications.models import (
    EmailSection,
    EmailTemplate,
    Person,
    PersonCategory,
    RecipientList,
    RecipientListMember,
)


def category(slug):
    return PersonCategory.objects.get(slug=slug)


def person(email, *slugs, **extra):
    found = Person.objects.create(name=email.split("@")[0], email=email, **extra)
    found.categories.set(category(slug) for slug in slugs)
    return found


def template(event="shed_sold", categories=("sales", "marketing"), enabled=True):
    made = EmailTemplate.objects.create(
        name="Test", event_type=event, subject="Sold {{serial}}", enabled=enabled
    )
    made.categories.set(category(slug) for slug in categories)
    return made


def section(owner, text="", *slugs, part="", **extra):
    made = EmailSection.objects.create(
        template=owner,
        position=owner.sections.count(),
        kind="part" if part else "text",
        part=part,
        text=text,
        everyone=not slugs,
        **extra,
    )
    made.categories.set(category(slug) for slug in slugs)
    return made


class WhoGetsWhat(TestCase):
    def setUp(self):
        self.shed = Shed.objects.create(
            serial="LS9", width="10", length="12", style="AFram", customer_code="C1"
        )
        self.data = {"shed": self.shed}
        self.email = template()
        section(self.email, "For everyone")
        section(self.email, "For sales", "sales")
        section(self.email, "For marketing", "marketing")

    def groups(self, **extra):
        return groups_for(template_spec(self.email), self.data, **extra)

    def bodies(self, groups):
        return {
            tuple(sorted(g.emails)): render_message(
                g.template, g.sections, self.data
            ).body
            for g in groups
        }

    def test_each_category_gets_only_its_sections(self):
        person("a@example.test", "sales")
        person("b@example.test", "marketing")
        bodies = self.bodies(self.groups())
        self.assertIn("For sales", bodies[("a@example.test",)])
        self.assertNotIn("For marketing", bodies[("a@example.test",)])
        self.assertNotIn("For sales", bodies[("b@example.test",)])

    def test_same_content_shares_one_email(self):
        person("a@example.test", "sales")
        person("c@example.test", "sales")
        self.assertEqual(
            sorted(self.groups()[0].emails), ["a@example.test", "c@example.test"]
        )

    def test_someone_in_two_categories_gets_one_email_with_both(self):
        person("a@example.test", "sales", "marketing")
        (body,) = self.bodies(self.groups()).values()
        self.assertIn("For sales", body)
        self.assertIn("For marketing", body)

    def test_everyone_means_everyone_on_this_email(self):
        person("shop@example.test", "shop")
        person("off@example.test", "sales", active=False)
        person("", "sales")
        self.assertEqual(self.groups(), [])

    def test_one_offs_get_exactly_what_was_picked(self):
        person("a@example.test", "sales")
        wanted = self.email.sections.get(text="For marketing").pk
        extra = OneOff("x@example.test", "X", frozenset({wanted, 999999}))
        bodies = self.bodies(self.groups(one_offs=[extra]))
        self.assertIn("For marketing", bodies[("x@example.test",)])
        self.assertNotIn("For everyone", bodies[("x@example.test",)])
        self.assertFalse(Person.objects.filter(email="x@example.test").exists())

    def test_someone_can_be_left_out_once(self):
        person("a@example.test", "sales")
        self.assertEqual(self.groups(skip=["A@example.test"]), [])

    def test_one_off_input_is_checked(self):
        person("a@example.test")
        post = QueryDict("extra-0-who=a&extra-0-section=3")
        self.assertEqual(parse_one_offs(post)[0].email, "a@example.test")
        typed = QueryDict("extra-0-who=New+<n@example.test>&extra-0-section=3")
        self.assertEqual(parse_one_offs(typed)[0].name, "New")
        for bad in (
            "extra-0-who=nobody&extra-0-section=3",
            "extra-0-who=not@valid&extra-0-section=3",
            "extra-0-who=a@example.test",
        ):
            with self.assertRaises(ComposeError):
                parse_one_offs(QueryDict(bad))

    def test_record_text_is_escaped_and_cannot_break_the_subject(self):
        self.shed.serial = "<b>LS9</b>\nBcc: x@example.test"
        self.email.sections.all().delete()
        section(self.email, "Serial {{serial}}")
        spec = template_spec(self.email)
        message = render_message(spec, spec.sections, self.data)
        self.assertNotIn("\n", message.subject)
        self.assertNotIn("<b>LS9</b>", message.html_body)

    def test_long_section_lists_still_make_a_usable_history_key(self):
        for _ in range(40):
            section(self.email, "More")
        person("a@example.test", "sales")
        self.assertLessEqual(len(rule_key("shed-sold", self.groups()[0])), 255)


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class SendingForAnEvent(TestCase):
    def setUp(self):
        from accounts.models import UserEmailCredential

        self.user = get_user_model().objects.create_user("seller")
        credential = UserEmailCredential(
            user=self.user, sender_email="s@example.test", is_enabled=True
        )
        credential.set_app_password("app password")
        credential.save()
        self.shed = Shed.objects.create(
            serial="LS9", width="10", length="12", style="AFram", customer_code="C1"
        )
        person("a@example.test", "sales")

    def send(self):
        event = Event("shed_sold", "sold:1", self.user, {"shed": self.shed})
        return send_for_event(event, prefix="shed-sold")

    def test_a_new_email_sends_once_when_on_and_never_when_off(self):
        email = template(enabled=False)
        section(email, part="sale_details")
        self.assertEqual(self.send(), [])
        EmailTemplate.objects.update(enabled=True)
        self.assertTrue(self.send()[0].accepted)
        self.assertTrue(self.send()[0].duplicate)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Customer ID: C1", mail.outbox[0].body)

    def test_a_broken_email_is_reported_and_does_not_raise(self):
        section(template(), part="gone")
        (result,) = self.send()
        self.assertIn("no longer has", result.message)
        self.assertEqual(mail.outbox, [])


class BuilderPages(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("boss", email="b@example.test")
        self.user.groups.add(AuthGroup.objects.get_or_create(name="Management")[0])
        self.client.force_login(self.user)
        self.email = EmailTemplate.objects.get(event_type="load_order")
        self.load = TruckLoad.objects.create(year=2026, load_number=7)
        Shed.objects.create(
            serial="LS1", width="10", length="12", style="AFram", load=self.load
        )

    def state(self):
        page = self.client.get(
            reverse("notifications:email_edit", args=[self.email.pk])
        )
        return page.context["builder"]["state"]

    def post(self, name, state, query=""):
        return self.client.post(
            reverse(f"notifications:{name}", args=[self.email.pk]) + query,
            json.dumps(state),
            content_type="application/json",
        )

    def test_only_management_and_admin_can_edit(self):
        self.client.force_login(get_user_model().objects.create_user("seller"))
        for url in (
            reverse("notifications:emails"),
            reverse("notifications:email_edit", args=[self.email.pk]),
            reverse("notifications:people"),
            reverse("notifications:brief_settings"),
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.post("email_save", {}).status_code, 403)

    def test_order_wording_and_audience_are_saved(self):
        state = self.state()
        first = state["sections"][0]["id"]
        state["sections"].reverse()
        state["sections"][0] |= {
            "everyone": False,
            "categories": [category("shop").pk],
        }
        state["sections"].append(
            {
                "kind": "text",
                "text": "Hi {{driver}}",
                "everyone": True,
                "categories": [],
            }
        )
        reply = self.post("email_save", state)
        self.assertEqual(reply.status_code, 200, reply.content)
        rows = list(self.email.sections.all())
        self.assertEqual(rows[-2].pk, first)  # kept its ID, and moved
        self.assertEqual(rows[-1].text, "Hi {{driver}}")
        self.assertEqual(rows[0].categories.get().slug, "shop")

    def test_a_second_editor_cannot_overwrite_the_first(self):
        state = self.state()
        self.assertEqual(self.post("email_save", state).status_code, 200)
        self.assertEqual(self.post("email_save", state).status_code, 409)

    def test_mistakes_are_named_and_nothing_is_saved(self):
        state = self.state()
        state["subject"] = "Load {{lod_number}}"
        state["sections"][0] |= {"everyone": False, "categories": []}
        state["sections"][1] |= {
            "everyone": False,
            "categories": [category("sales").pk],
        }
        problems = " ".join(self.post("email_save", state).json()["problems"])
        self.assertIn("{{lod_number}}", problems)
        self.assertIn("Section 1: choose who gets it", problems)
        self.assertIn("Section 2 goes to a category", problems)
        self.email.refresh_from_db()
        self.assertEqual(self.email.version, 1)
        self.assertEqual(self.post("email_save", {"no": 1}).status_code, 422)

    def test_the_order_email_cannot_be_on_without_buildsheets_for_the_shop(self):
        state = self.state() | {"enabled": True}
        for row in state["sections"]:
            if row["part"] == "buildsheets":
                row |= {"everyone": False, "categories": [category("transport").pk]}
        self.assertIn(
            "Shop has to get", self.post("email_save", state).content.decode()
        )
        self.assertEqual(enabled_templates("load_order"), [])

    def test_the_brief_email_cannot_be_on_without_the_pdf_for_the_driver(self):
        self.email = EmailTemplate.objects.get(event_type="loading_brief")
        state = self.state() | {"enabled": True}
        self.assertEqual(self.post("email_save", state).status_code, 200)
        haul = category("transport").pk
        state = self.state() | {"categories": [haul]}
        for row in state["sections"]:
            if row["part"] == "loading_brief":
                row |= {"everyone": False, "categories": [haul]}
        reply = self.post("email_save", state)
        self.assertIn("driver has to get", reply.content.decode())

    def test_preview_shows_unsaved_changes_as_one_category(self):
        state = self.state()
        state["sections"][0]["text"] = "Unsaved wording for {{load_number}}"
        shop = self.post("email_preview", state, f"?as={category('shop').pk}").json()
        haul = self.post(
            "email_preview", state, f"?as={category('transport').pk}"
        ).json()
        self.assertIn("Unsaved wording for 2026-7", shop["html"])
        self.assertEqual(shop["files"], ["Load 2026-7 buildsheets.pdf"])
        self.assertIn("Load 2026-7 Loading Brief.pdf", haul["files"])
        self.assertNotIn("reply to confirm", haul["html"])

    def test_new_emails_can_start_from_a_copy(self):
        url = reverse("notifications:email_create")
        self.client.post(
            url, {"name": "Second", "event": "load_order", "copy": self.email.pk}
        )
        made = EmailTemplate.objects.get(name="Second")
        self.assertFalse(made.enabled)
        self.assertEqual(made.sections.count(), self.email.sections.count())
        self.assertEqual(self.email.sections.count(), 8)

    def test_an_email_that_is_on_cannot_be_deleted(self):
        EmailTemplate.objects.update(enabled=True)
        url = reverse("notifications:email_delete", args=[self.email.pk])
        self.client.post(url)
        self.assertTrue(EmailTemplate.objects.filter(pk=self.email.pk).exists())
        EmailTemplate.objects.update(enabled=False)
        self.client.post(url)
        self.assertFalse(EmailTemplate.objects.filter(pk=self.email.pk).exists())

    def test_a_driver_can_be_given_an_email(self):
        driver = TruckLoadDriver.objects.create(display_name="Sam Hauler")
        url = reverse("notifications:person_create")
        page = self.client.get(f"{url}?driver={driver.pk}")
        self.assertContains(page, "Sam Hauler")
        self.client.post(
            url,
            {
                "name": "Sam Hauler",
                "email": "sam@example.test",
                "driver": driver.pk,
                "active": "on",
            },
        )
        self.assertEqual(driver.person.email, "sam@example.test")
        again = self.client.post(url, {"name": "Twin", "email": "SAM@example.test"})
        self.assertContains(again, "already has this address", status_code=422)

    def test_the_shop_category_cannot_be_deleted(self):
        boss = get_user_model().objects.create_superuser("root")
        self.client.force_login(boss)
        shop = category("shop")
        self.client.post(
            reverse("admin:notifications_personcategory_delete", args=[shop.pk]),
            {"post": "yes"},
        )
        self.client.post(
            reverse("admin:notifications_personcategory_changelist"),
            {"action": "delete_selected", "_selected_action": shop.pk, "post": "yes"},
        )
        self.assertTrue(PersonCategory.objects.filter(slug="shop").exists())


class CopyingTheOldLists(TestCase):
    def test_everyone_is_copied_once_and_nothing_old_changes(self):
        seed = import_module("notifications.migrations.0007_seed_people_and_emails")
        shop = RecipientList.objects.get(slug="load-order")
        sold = RecipientList.objects.get(slug="sold-shed")
        RecipientListMember.objects.create(
            recipient_list=shop, email="Pat@example.test", name="Pat Doe"
        )
        RecipientListMember.objects.create(
            recipient_list=sold, email="pat@example.test"
        )
        SetTagEmailRecipient.objects.create(email="tag@example.test")
        TruckLoadDriver.objects.create(display_name="pat doe")
        TruckLoadDriver.objects.create(display_name="Lee Hauler")
        before = RecipientListMember.objects.count()
        seed.seed(apps, None)
        seed.seed(apps, None)  # running it again adds nobody
        # Jacob is on the sold-shed list from an earlier migration.
        self.assertEqual(Person.objects.exclude(name="Jacob").count(), 3)
        pat = Person.objects.get(name="Pat Doe")
        self.assertEqual([c.slug for c in pat.categories.all()], ["shop"])
        self.assertEqual(pat.driver.display_name, "pat doe")
        self.assertIn("Sold shed emails", pat.source)
        self.assertFalse(
            Person.objects.get(email="tag@example.test").categories.exists()
        )
        self.assertEqual(Person.objects.get(name="Lee Hauler").email, "")
        self.assertEqual(RecipientListMember.objects.count(), before)
        self.assertFalse(EmailTemplate.objects.filter(enabled=True).exists())
