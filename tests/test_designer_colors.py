import asyncio
import json

import pytest
from django.test import Client
from django.urls import reverse

COLORS = [
    {
        "name": "White",
        "hex": "#ffffff",
        "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "all"),
    },
    {
        "name": "Red",
        "hex": "#aa0000",
        "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "all"),
    },
]


@pytest.mark.django_db
def test_color_order_is_shared_and_survives_staff_logout(django_user_model):
    staff = django_user_model.objects.create_user(
        username="palette-admin", is_staff=True
    )
    user = django_user_model.objects.create_user(username="palette-reader")
    editor, reader = Client(), Client()
    editor.force_login(staff)
    reader.force_login(user)
    url = reverse("designer-colors")
    order = list(reversed(COLORS))
    assert editor.post(url, order, content_type="application/json").status_code == 200
    editor.logout()
    assert reader.get(url).json()["colors"] == order
    assert reader.post(url, COLORS, content_type="application/json").status_code == 403
    assert reader.delete(url).status_code == 403
    assert reader.get(url).json()["colors"] == order


@pytest.mark.django_db
@pytest.mark.parametrize(
    "invalid",
    [
        None,
        [],
        "invalid",
        [{}],
        [{**COLORS[0], "hex": "javascript:bad"}],
        [{**COLORS[0], "use": {}}],
    ],
)
def test_invalid_palette_does_not_overwrite_colors(client, django_user_model, invalid):
    client.force_login(
        django_user_model.objects.create_user(username="staff", is_staff=True)
    )
    url = reverse("designer-colors")
    assert client.post(url, COLORS, content_type="application/json").status_code == 200
    assert (
        client.post(
            url, json.dumps(invalid), content_type="application/json"
        ).status_code
        == 400
    )
    assert client.get(url).json()["colors"] == COLORS


@pytest.mark.django_db
def test_palette_requires_login_and_csrf_and_can_reset(django_user_model):
    url = reverse("designer-colors")
    client = Client(enforce_csrf_checks=True)
    assert client.get(url).status_code == 302
    client.force_login(
        django_user_model.objects.create_user(username="staff", is_staff=True)
    )
    assert client.get(url).json()["colors"] is None
    assert client.post(url, COLORS, content_type="application/json").status_code == 403
    assert client.delete(url).status_code == 403
    client.get(reverse("shed-designer"))
    headers = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
    assert (
        client.post(url, COLORS, content_type="application/json", **headers).status_code
        == 200
    )
    assert client.delete(url, **headers).status_code == 200
    assert client.get(url).json()["colors"] is None


@pytest.mark.django_db
def test_anonymous_designer_embeds_shared_palette_without_exposing_writes(
    django_user_model,
):
    editor = Client()
    editor.force_login(
        django_user_model.objects.create_user(username="palette-staff", is_staff=True)
    )
    colors = [{**COLORS[0], "name": "</script><script>alert(1)</script>"}, COLORS[1]]
    url = reverse("designer-colors")
    assert editor.post(url, colors, content_type="application/json").status_code == 200
    visitor = Client()
    page = visitor.get(reverse("shed-designer"))
    assert page.status_code == 200
    assert page.context["designer_color_catalog"] == colors
    html = page.content.decode()
    assert 'id="designer-color-catalog" type="application/json"' in html
    assert colors[0]["name"] not in html
    assert 'data-can-manage-colors="false"' in html
    assert visitor.post(url, COLORS, content_type="application/json").status_code == 302


@pytest.mark.django_db(transaction=True)
def test_browser_session_setup_works_with_an_active_event_loop():
    from e2e_tests.designer_helpers import designer_session_cookie

    async def active_browser_loop():
        return designer_session_cookie("browser-loop-staff", staff=True)

    cookie = asyncio.run(active_browser_loop())
    reader = Client()
    reader.cookies["sessionid"] = cookie
    assert reader.get(reverse("designer-colors")).status_code == 200
