"""Going ahead with a note and using a hand-drawn sheet, in a browser."""

from io import BytesIO

import pytest
from inventory.models import OrderGap, Shed, ShedSheet
from playwright.sync_api import expect
from reportlab.pdfgen import canvas

from .test_designer_import import in_database
from .test_load_clamps import review  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_note_and_hand_drawn_sheet(review):  # noqa: F811
    page, (_, wide, _) = review
    in_database(lambda: Shed.objects.update(customer_code="GAGA"))
    load = page.url.split("/loads/")[1].split("/")[0]
    page.get_by_role("link", name="Order readiness", exact=True).click()
    section = page.locator("section", has_text="LS264171").last
    check = section.locator("li", has_text="Staff approval")
    check.get_by_text("Go ahead anyway").click()
    gap = check.get_by_label("What couldn't CrossCut do?")
    check.get_by_label("Reason").select_option("correct")
    expect(gap).to_be_disabled()
    check.get_by_label("Reason").select_option("gap")
    expect(gap).to_be_enabled()
    gap.fill("Angled wall")
    check.get_by_label("Why it's all right to continue").fill("Drawn on the sheet")
    check.get_by_role("button", name="Save note").click()
    expect(section).to_contain_text("Going ahead")
    expect(section).to_contain_text("Drawn on the sheet")
    assert page.url.endswith(f"/loads/{load}/")

    section.get_by_role("link", name="Buildsheet", exact=True).click()
    sheet = BytesIO()
    drawing = canvas.Canvas(sheet)
    drawing.drawString(72, 700, "BY HAND")
    drawing.save()
    page.get_by_label("PDF or photo").set_input_files(
        {"name": "s.pdf", "mimeType": "application/pdf", "buffer": sheet.getvalue()}
    )
    page.get_by_label("What couldn't CrossCut do?").fill("Angled wall")
    page.get_by_role("button", name="Save sheet").click()
    expect(page.locator("body")).to_contain_text("Used instead of CrossCut's")
    assert in_database(lambda: ShedSheet.objects.get().shed_id) == wide
    assert in_database(OrderGap.objects.count) == 1
