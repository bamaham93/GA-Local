"""Releasing a load and ordering from it, in a browser."""

import pytest
from inventory.models import LoadRelease, Shed, TruckLoad
from notifications.models import NotificationRule, RecipientListMember
from playwright.sync_api import expect

from .test_designer_import import in_database
from .test_load_clamps import review  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def turn_on():
    Shed.objects.update(status="toord", customer_code="GAGA")
    from importlib import import_module

    from django.apps import apps

    # A flushed test database has lost the seeded rule.
    import_module("notifications.migrations.0005_seed_load_order_rule").create_rule(
        apps, None
    )
    rule = NotificationRule.objects.get(slug="load-order")
    rule.enabled = True
    rule.save()
    RecipientListMember.objects.get_or_create(
        recipient_list=rule.recipient_list, email="shop@example.test"
    )


def test_release_then_order_are_separate(review):  # noqa: F811
    page, _ = review
    in_database(turn_on)
    page.get_by_role("link", name="Release and Order").click()
    order = page.get_by_role("region", name="2. Order by email")
    expect(order).to_contain_text("Release the packet first")
    page.get_by_label("Why it's all right to release").fill("Reviewed by phone")
    page.get_by_label("Note to the shop").fill("Rush LS264171 if you can")
    page.get_by_role("button", name="Release packet").click()
    expect(page.locator("body")).to_contain_text("Nothing was sent")
    assert in_database(lambda: TruckLoad.objects.get().ordered) is False
    expect(order).to_contain_text("shop@example.test")
    expect(order).to_contain_text("Rush LS264171 if you can")
    expect(order.get_by_role("button", name="Order this load")).to_be_visible()

    in_database(lambda: Shed.objects.filter(serial="LS264171").update(trim_color="Whi"))
    page.reload()
    expect(page.locator("body")).to_contain_text("LS264171 (changed)")
    expect(order.get_by_role("button", name="Order this load")).to_have_count(0)
    assert in_database(LoadRelease.objects.count) == 1
