"""Reviewer initials as a dynamic field on generated buildsheet layouts."""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from inventory.buildsheet_native import validate_native
from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, Shed
from pypdf import PdfReader

pytestmark = [pytest.mark.django_db, pytest.mark.fast]

TEXT = "Reviewed: {{reviewer_1_initials}} / {{reviewer_2_initials}}"


def test_marking_a_shed_reviewed_prints_initials(client):
    shed = Shed.objects.create(
        serial="INITIALS",
        width="10",
        length="16",
        style="AFram",
        status="toord",
        siding_color="Whi",
        roofing_color="CGray",
    )
    element = {"type": "text", "x": 36, "y": 40, "w": 300, "h": 24, "text": TEXT}
    layout = BuildsheetLayout.objects.create(
        name="Initials",
        layout_data=validate_native({"format": "native-v1", "elements": [element]}),
    )

    def printed():
        current = Shed.objects.get(pk=shed.pk)
        pdf = Buildsheet(current, layout=layout).generate(for_release=True)
        return PdfReader(pdf).pages[0].extract_text().strip()

    def review(username, first, last):
        user = User.objects.create_superuser(
            username, password="x", first_name=first, last_name=last
        )
        client.force_login(user)
        client.post(reverse("mark_shed_reviewed", args=[shed.pk]))

    assert printed() == "Reviewed:  /"
    review("first", "Alex", "Baker")
    assert printed() == "Reviewed: AB /"
    review("second", "Casey", "Drew")
    assert printed() == "Reviewed: AB / CD"

    # A color change needs a fresh review, so the initials come off.
    changed = Shed.objects.get(pk=shed.pk)
    changed.siding_color = "Bla"
    changed.save()
    assert printed() == "Reviewed:  /"
