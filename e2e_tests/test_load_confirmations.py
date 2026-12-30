"""Receiving or creating a load asks first, and Cancel changes nothing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db import connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from inventory.models import TruckLoad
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
def load(page, live_server):
    def setup():
        user = User.objects.create_user("planner", is_staff=True)
        user.groups.add(Group.objects.get_or_create(name="Management")[0])
        client = Client()
        client.force_login(user)
        today = timezone.localdate()
        load = TruckLoad.objects.create(
            year=today.year, load_number=4, pickup_date=today
        )
        return client.cookies[settings.SESSION_COOKIE_NAME].value, load

    session, load = db(setup)
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session,
                "url": live_server.url,
            }
        ]
    )
    return load


def answer(page, accept):
    """Answer the next dialog and keep the questions that were asked."""
    asked = []

    def handle(dialog):
        asked.append(dialog.message)
        if accept:
            dialog.accept()
        else:
            dialog.dismiss()

    page.once("dialog", handle)
    return asked


@pytest.mark.parametrize(
    ("url_name", "button"),
    [("load_planning_dashboard", "Mark Received"), ("loads", "Receive Load")],
)
def test_receiving_a_load_asks_first(page, live_server, load, url_name, button):
    page.goto(live_server.url + reverse(url_name))
    if url_name == "loads":
        page.get_by_role("button", name="View Details").click()
    posts = []
    page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
    receive = page.get_by_role("button", name=button)

    asked = answer(page, accept=False)
    receive.click()
    pickup = load.pickup_date
    assert f"Load {load.year}-4 (pickup {pickup:%B} {pickup.day}, {pickup.year})" in (
        asked[0]
    )
    assert posts == []
    assert db(lambda: TruckLoad.objects.get(pk=load.pk).received_date) is None

    answer(page, accept=True)
    receive.click()
    expect(page.get_by_text(f"Received Load {load}")).to_be_visible()
    assert isinstance(db(lambda: TruckLoad.objects.get(pk=load.pk).received_date), date)


def test_adding_the_next_load_asks_first(page, live_server, load):
    page.goto(live_server.url + reverse("load_planning_dashboard"))
    add = page.get_by_role("button", name=f"Add Next Load ({load.year}-5)")

    asked = answer(page, accept=False)
    add.click()
    assert asked == [f"Create Load {load.year}-5?"]
    assert db(TruckLoad.objects.count) == 1

    answer(page, accept=True)
    add.click()
    expect(
        page.get_by_role("button", name=f"Add Next Load ({load.year}-6)")
    ).to_be_visible()
    assert db(lambda: TruckLoad.objects.filter(load_number=5).count()) == 1
