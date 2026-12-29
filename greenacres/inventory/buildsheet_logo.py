"""The company logo as a placeable element on both buildsheet formats."""

from django.contrib.staticfiles import finders

# The same artwork as the 3D Designer and its customer sheet.
LOGO_STATIC_PATH = "shed_designer/logo.png"


def draw_logo(pdf, rect):
    """Fit the logo inside ``rect`` without stretching it."""
    path = finders.find(LOGO_STATIC_PATH)
    if path:
        pdf.drawImage(path, *rect, mask="auto", preserveAspectRatio=True, anchor="c")
