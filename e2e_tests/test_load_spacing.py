"""Space between items on Load Review, in a browser."""

import pytest
from playwright.sync_api import expect

from .test_load_clamps import review  # noqa: F401
from .test_load_real_view import stop_drawing

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_unmeasured_signature_eaves_are_flagged_until_entered(review):  # noqa: F811
    page, (_, wide, _) = review
    panel = page.locator("#load-spacing")
    expect(panel.locator("summary")).to_contain_text("1 to measure")
    panel.locator("summary").click()
    rows = panel.locator("tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(1)).to_contain_text("LS264171 → LS264170")
    expect(rows.nth(1)).to_contain_text(
        "Signature eaves on LS264171 are not measured. No room is planned for them"
    )
    expect(rows.nth(2)).to_contain_text("to spare behind the last roof")

    # Clamps go on the leading eave, so the room is ahead of the shed that has them.
    expect(rows.nth(0)).not_to_contain_text("clamps")
    page.locator(f"#clamp-{wide}").select_option("yes")
    expect(rows.nth(0)).to_contain_text('6" clamps')
    expect(rows.nth(1)).not_to_contain_text("clamps")

    page.get_by_role("button", name="Edit length defaults").click()
    field = page.get_by_label("Signature eaves per side (inches)")
    expect(field).to_have_value("")
    field.fill("2")
    field.blur()
    expect(panel.locator("summary")).to_contain_text("All clear")
    expect(rows.nth(1)).to_contain_text('2" roof ahead')
    page.get_by_role("button", name="Done").click()

    gap = page.get_by_label("Gap between consecutive items (inches)")
    page.get_by_role("button", name="Edit length defaults").click()
    gap.fill("0")
    gap.blur()
    expect(rows.nth(1)).to_contain_text("Too tight. No gap is planned")
    expect(panel.locator("summary")).to_contain_text("to fix")


def test_a_failed_check_says_so(review):  # noqa: F811
    page, _ = review
    stop_drawing(page)
    page.reload()
    expect(page.locator("#load-spacing")).to_contain_text("could not be checked")
