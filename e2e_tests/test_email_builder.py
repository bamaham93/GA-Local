"""Building an email by dragging sections, then ordering a load with it."""

from importlib import import_module

import pytest
from inventory.models import Shed, TruckLoad, TruckLoadDriver
from notifications.models import EmailTemplate, Person, PersonCategory
from playwright.sync_api import expect

from .test_designer_import import in_database
from .test_load_clamps import review  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def set_up():
    from django.apps import apps
    from django.contrib.auth import get_user_model

    # A flushed test database has lost the seeded emails.
    import_module("notifications.migrations.0007_seed_people_and_emails").seed(
        apps, None
    )
    get_user_model().objects.update(is_superuser=True, is_staff=True)
    Shed.objects.update(status="toord", customer_code="GAGA")
    for email, slug in (
        ("shop@example.test", "shop"),
        ("office@example.test", "back-office"),
        ("haul@example.test", "transport"),
    ):
        person = Person.objects.create(name=slug.title(), email=email)
        person.categories.add(PersonCategory.objects.get(slug=slug))
    driver = TruckLoadDriver.objects.create(display_name="Sam Hauler")
    Person.objects.create(name="Sam Hauler", email="sam@example.test", driver=driver)
    TruckLoad.objects.update(driver=driver)
    return EmailTemplate.objects.get(event_type="load_order").pk


def titles(page):
    return page.locator("#sections .builder-section strong").all_inner_texts()


def test_drag_save_preview_and_order(review, tmp_path):  # noqa: F811
    page, _ = review
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    review_url = page.url
    base = review_url.split("/delivery")[0]
    pk = in_database(set_up)
    page.goto(f"{base}/notifications/emails/{pk}/")
    sections = page.locator("#sections .builder-section")
    expect(sections).to_have_count(8)

    page.set_viewport_size({"width": 1400, "height": 2600})

    # Move the last section to the top, then drag a new one in below it.
    sections.nth(7).get_by_title("Drag to move").drag_to(
        sections.nth(0), target_position={"x": 60, "y": 4}
    )
    assert titles(page)[0].startswith("Loading Brief")
    page.locator(".builder-choice", has_text="Shade structures").drag_to(
        sections.nth(1), target_position={"x": 60, "y": 4}
    )
    expect(sections).to_have_count(9)
    assert titles(page)[1] == "Shade structures"
    # The arrow keys do the same as dragging.
    sections.nth(1).get_by_title("Drag to move").press("ArrowUp")
    assert titles(page)[0] == "Shade structures"

    # Write a section for transport only, with a fill-in.
    page.get_by_role("button", name="Add Text", exact=True).click()
    page.get_by_label("Text of section 10").fill("Back in by ")
    page.locator("#fill-ins").get_by_role("button", name="Pickup date").click()
    expect(page.get_by_label("Text of section 10")).to_have_value(
        "Back in by {{pickup_date}}"
    )
    page.get_by_role("group", name="Who gets section 10").get_by_text(
        "Transport/Operations"
    ).click()
    frame = page.frame_locator("#preview-frame")
    page.get_by_label("What this person sees").select_option("Transport/Operations")
    expect(frame.locator("body")).to_contain_text("Back in by")
    expect(page.locator("#preview-files")).to_contain_text("Loading Brief.pdf")
    page.get_by_label("What this person sees").select_option("Shop")
    expect(page.locator("#preview-files")).not_to_contain_text("Loading Brief.pdf")
    expect(frame.locator("body")).not_to_contain_text("Back in by")

    page.get_by_label("Turned on").check()
    page.get_by_role("button", name="Save changes").click()
    expect(page.locator("#builder-status")).to_contain_text("This email is on")
    page.reload()
    expect(sections).to_have_count(10)
    page.screenshot(path=str(tmp_path / "builder.png"), full_page=True)

    # Release and look at who gets what. The sheds are drawn for the brief.
    page.goto(review_url)
    page.get_by_role("link", name="Release and Order").click()
    page.get_by_label("Why it's all right to release").fill("Reviewed by phone")
    page.get_by_role("button", name="Release packet").click()
    order = page.get_by_role("region", name="2. Order by email")
    expect(order.locator("[data-email-group]")).to_have_count(2)
    expect(order.locator("#brief-picture-status")).to_contain_text(
        "shows the real sheds", timeout=30000
    )
    order.get_by_role("button", name="Add someone just this once").click()
    order.get_by_label("Pick a person or type an address").fill("x@example.test")
    order.get_by_label("Office, office@example.test").or_(
        order.get_by_label("Back-Office, office@example.test")
    ).uncheck()
    page.screenshot(path=str(tmp_path / "order.png"), full_page=True)
    posted = []
    page.on(
        "request",
        lambda r: posted.append(r.post_data or "") if r.method == "POST" else None,
    )
    order.get_by_role("button", name="Order this load").click()
    expect(page.locator("body")).to_contain_text("not marked ordered")
    assert "skip=office%40example.test" in posted[0]
    assert "extra-0-who=x%40example.test" in posted[0]
    assert in_database(lambda: TruckLoad.objects.get().ordered) is False
    assert errors == []
