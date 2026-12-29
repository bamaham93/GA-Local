"""The logo element, and the outline of a box that holds the shed's notes."""

import json
from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.urls import reverse
from inventory.buildsheet_logo import LOGO_STATIC_PATH
from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, Shed
from pypdf import PdfReader

pytestmark = [pytest.mark.django_db, pytest.mark.fast]


def make_shed(notes=""):
    return Shed.objects.create(
        serial="LOGOTEST",
        width="10",
        length="16",
        style="AFram",
        status="toord",
        siding_color="Whi",
        trim_color="Whi",
        door_color="Whi",
        roofing_color="CGray",
        notes=notes,
    )


def save_layout(client, data):
    client.force_login(User.objects.create_superuser("logo", "l@example.test", "x"))
    initial = {"format": "native-v1", "elements": []} if "format" in data else {}
    layout = BuildsheetLayout.objects.create(name="Logo", layout_data=initial)
    response = client.post(
        reverse("buildsheet_layout_save", args=[layout.pk]),
        json.dumps({"layout_data": data, "is_default": False}),
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    layout.refresh_from_db()
    return layout


def render(shed, layout):
    pdf = Buildsheet(shed, layout=layout).generate(for_release=True)
    return PdfReader(pdf).pages[0]


def placed_images(page):
    """Return (x, y, width, height) in points for every image on the page."""
    found = []

    def visit(operator, operands, cm, tm):
        if operator == b"Do":
            found.append((cm[4], cm[5], cm[0], cm[3]))

    page.extract_text(visitor_operand_before=visit)
    return found


def test_logo_artwork_exists():
    assert finders.find(LOGO_STATIC_PATH)


def test_native_logo_keeps_its_proportions(client):
    logo = {"type": "logo", "x": 30, "y": 40, "w": 200, "h": 200}
    layout = save_layout(client, {"format": "native-v1", "elements": [logo]})
    assert layout.layout_data["elements"] == [logo]
    [(x, y, width, height)] = placed_images(render(make_shed(), layout))
    assert (x, width) == pytest.approx((30, 200), abs=0.1)
    assert width / height == pytest.approx(696 / 235, rel=0.01)
    # Centred in the box, whose middle is 652 points above the page bottom.
    assert y + height / 2 == pytest.approx(652, abs=0.1)


def test_overlay_logo_prints_in_its_box(client):
    logo = {"type": "logo", "anchor": "center", "x": 1239, "y": 1614}
    layout = save_layout(client, {"Green Acres Logo": {**logo, "w": 729, "h": 250}})
    # The first image is the scanned form behind the elements.
    _, (x, y, width, height) = placed_images(render(make_shed(), layout))
    assert (x + width / 2, y + height / 2) == pytest.approx((306, 396), abs=0.1)
    assert width / height == pytest.approx(696 / 235, rel=0.01)


@pytest.mark.parametrize("notes", ["Hinge door left.", ""])
def test_notes_box_prints_its_outline(client, notes):
    box = {"type": "box", "x": 60, "y": 300, "w": 300, "h": 100, "font_size": 10}
    box |= {"text": "{{notes}}", "style": "outline"}
    layout = save_layout(client, {"format": "native-v1", "elements": [box]})
    page = render(make_shed(notes), layout)
    drawn = page.get_contents().get_data().decode("latin1")
    assert "60 392 300 100 re S" in drawn
    assert notes in page.extract_text()


def test_notes_text_element_has_no_outline(client):
    text = {"type": "text", "x": 60, "y": 300, "w": 300, "h": 100, "text": "{{notes}}"}
    layout = save_layout(client, {"format": "native-v1", "elements": [text]})
    page = render(make_shed("Hinge door left."), layout)
    assert b" re S" not in page.get_contents().get_data()


def test_overflowing_notes_box_still_warns(client):
    box = {"type": "box", "x": 60, "y": 300, "w": 100, "h": 24, "text": "{{notes}}"}
    layout = save_layout(client, {"format": "native-v1", "elements": [box]})
    shed = make_shed("long instruction " * 40)
    with pytest.raises(ValueError, match="overflow"):
        Buildsheet(shed, layout=layout).generate(for_release=True)
    pdf = Buildsheet(shed, layout=layout).generate().getvalue()
    text = "".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    assert "NOTES OVERFLOW" in text
