"""Inline forms save when a field changes, without a Save button."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db import connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from inventory.models import ChecklistTemplate, Shed, TruckLoad, TruckLoadDriver
from leadtime.models import LeadTime, Manufacturer
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def db(function):
    """Playwright's sync API runs an event loop, so use the ORM from a thread."""

    def run():
        try:
            return function()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(run).result()


@pytest.fixture
def saves(page, live_server):
    """Sign in a manager and record every POST the page sends."""

    def sign_in():
        user = User.objects.create_user("planner", is_staff=True)
        user.groups.add(Group.objects.get_or_create(name="Management")[0])
        client = Client()
        client.force_login(user)
        return client.cookies[settings.SESSION_COOKIE_NAME].value

    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": db(sign_in),
                "url": live_server.url,
            }
        ]
    )
    posts = []
    page.on(
        "request",
        lambda request: request.method == "POST" and posts.append(request.post_data),
    )
    return posts


def make_shed(**fields):
    return Shed.objects.create(
        **{
            "serial": "AUTO1",
            "width": "10",
            "length": "16",
            "style": "M",
            "siding_painted": True,
            "siding_color": "Black",
            "trim_color": "Black",
            "roofing_color": "DBla",
            "status": Shed.Status.TO_ORDER,
            **fields,
        }
    )


def test_wishlist_load_saves_and_rejected_choice_reverts(page, live_server, saves):
    def setup():
        loads = [
            TruckLoad.objects.create(year=2027, load_number=number) for number in (1, 2)
        ]
        return make_shed(), *loads

    shed, first, second = db(setup)
    page.goto(live_server.url + reverse("wishlist"))
    form = page.locator(f"#designer-shed-{shed.pk} form")
    expect(form.get_by_role("button")).to_have_count(0)
    audit = page.locator("#load-audit-summary .badge")
    expect(audit).to_have_text("1")

    form.locator("select").select_option(str(first.pk))
    expect(form.get_by_role("status")).to_have_text("Saved")
    db(shed.refresh_from_db)
    assert shed.load_id == first.pk
    expect(audit).to_have_text("0")

    db(lambda: TruckLoad.objects.filter(pk=second.pk).delete())
    form.locator("select").select_option(str(second.pk))
    expect(form.get_by_role("status")).to_contain_text("Not saved")
    expect(form.locator("select")).to_have_value(str(first.pk))
    db(shed.refresh_from_db)
    assert shed.load_id == first.pk


def test_expired_session_is_not_reported_as_saved(page, live_server, saves):
    shed, load = db(
        lambda: (make_shed(), TruckLoad.objects.create(year=2027, load_number=1))
    )
    page.goto(live_server.url + reverse("wishlist"))
    page.context.clear_cookies()
    form = page.locator(f"#designer-shed-{shed.pk} form")
    form.locator("select").select_option(str(load.pk))
    expect(form.get_by_role("status")).to_contain_text("Not saved")
    expect(form.locator("select")).to_have_value("")


def test_review_load_dates_and_driver(page, live_server, saves):
    def setup():
        load = TruckLoad.objects.create(
            year=2027, load_number=1, pickup_date=date(2027, 6, 1)
        )
        driver = TruckLoadDriver.objects.create(display_name="Driver One")
        return load, driver, make_shed(load=load)

    load, driver, shed = db(setup)
    page.goto(live_server.url + reverse("review_load", args=[load.pk]))
    dates = page.locator("#load-dates")
    status = dates.get_by_role("status")

    # A typed date passes through other valid dates. Only the finished one is saved.
    pickup = page.get_by_label("Pickup Date")
    pickup.focus()
    page.keyboard.type("07152028", delay=30)
    page.wait_for_timeout(300)
    assert saves == []
    page.keyboard.press("Enter")
    expect(status).to_have_text("Saved")
    pickup.blur()
    assert len(saves) == 1
    db(load.refresh_from_db)
    assert load.pickup_date == date(2028, 7, 15)

    page.get_by_label("Received Date").fill("2028-07-01")
    expect(status).to_contain_text("Cannot be before the pickup date")
    page.get_by_label("Received Date").fill("")
    expect(status).to_have_text("Saved")

    ordered = page.get_by_label("Ordered", exact=True)
    page.once("dialog", lambda dialog: dialog.dismiss())
    ordered.click()
    expect(ordered).not_to_be_checked()
    db(load.refresh_from_db)
    assert not load.ordered

    page.once("dialog", lambda dialog: dialog.accept())
    ordered.click()
    expect(page.locator("#mark-load-ordered")).to_contain_text("Update Ordered Date")
    expect(ordered).to_be_checked()
    expect(page.get_by_label("Ordered Date")).to_have_value(
        timezone.localdate().isoformat()
    )
    db(shed.refresh_from_db)
    assert shed.status == Shed.Status.ORDERED

    page.get_by_label("Driver", exact=True).select_option(str(driver.pk))
    expect(
        page.locator("form", has=page.get_by_label("Driver", exact=True)).get_by_role(
            "status"
        )
    ).to_have_text("Saved")
    db(load.refresh_from_db)
    assert load.driver_id == driver.pk
    assert load.pickup_date == date(2028, 7, 15)


def test_dashboard_dates_save_in_place_and_keep_the_order(page, live_server, saves):
    load = db(
        lambda: TruckLoad.objects.create(
            year=2027, load_number=1, ordered=True, order_date=date(2027, 5, 1)
        )
    )
    url = live_server.url + reverse("load_planning_dashboard") + "?scope=no_date"
    page.goto(url)
    header = page.locator(f"#load-{load.pk}-header")
    header.get_by_role("button", name="Update Dates").click()
    pickup = page.get_by_role("textbox", name="Pickup Date")
    received = page.get_by_role("textbox", name="Received Date")
    status = page.locator(f"#load-{load.pk}-dates").get_by_role("status")

    # Correcting a rejected date through the other field saves both.
    received.fill("2027-06-03")
    expect(status).to_contain_text("Set the pickup date first")
    pickup.fill("2027-06-01")
    expect(status).to_have_text("Saved")
    expect(header).to_contain_text("June 3, 2027")
    received.fill("")
    expect(header).not_to_contain_text("June 3, 2027")
    expect(header).to_contain_text("June 1, 2027")
    expect(header).not_to_contain_text("Missing pickup date")
    expect(page.locator("#operational-process")).not_to_contain_text("missing pickup")
    expect(page.locator("#load-scopes .badge")).to_have_text(["1"])  # Active only
    expect(pickup).to_be_visible()
    assert page.url == url
    db(load.refresh_from_db)
    assert load.pickup_date == date(2027, 6, 1)
    assert load.received_date is None
    assert load.ordered
    assert load.order_date == date(2027, 5, 1)


def test_lead_time_updates_the_calculator(page, live_server, saves):
    lead_time = db(
        lambda: LeadTime.objects.create(
            manufacturer=Manufacturer.objects.create(
                code="AUTO", name="Auto Vendor", category="furniture"
            ),
            product_line="Benches",
            leadtime_units="wks",
            lead_time="4",
        )
    )
    page.goto(live_server.url + reverse("pos:lead_time_calculator"))
    field = page.locator(f"#lead-time-{lead_time.pk}")
    status = page.locator("form", has=field).get_by_role("status")
    row = page.locator("#lead-time-rows-furniture tr", has_text="Auto Vendor")
    expect(row).to_contain_text("4")

    field.fill("soon")
    field.press("Enter")
    expect(status).to_contain_text("such as 6 or 6-8")
    expect(field).to_have_value("soon")
    field.fill("6-8")
    field.press("Enter")
    expect(status).to_have_text("Saved")
    expect(row).to_contain_text("6-8")


def test_choosing_a_checklist_assigns_it(page, live_server, saves):
    shed, template = db(
        lambda: (
            make_shed(),
            ChecklistTemplate.objects.create(name="Site visit", target_type="shed"),
        )
    )
    page.goto(live_server.url + reverse("checklist_detail", args=["shed", shed.pk]))
    page.get_by_label("Assign checklist").select_option(str(template.pk))
    expect(page.get_by_role("button", name="Remove Site visit")).to_be_visible()
