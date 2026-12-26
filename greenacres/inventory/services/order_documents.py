"""The buildsheets that go out for a shed or a whole load (#686).

A shed uses CrossCut's buildsheet unless someone uploaded their own. Extra pages follow it.
"""

from __future__ import annotations

from io import BytesIO

from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, ShedSheet
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # a phone photo; it is made smaller before saving
MAX_STORED_BYTES = 4 * 1024 * 1024  # the weekly backup email has a size limit
MAX_PAGES = 10
PHOTO_PIXELS = (1700, 2200)  # 200 dots per inch on letter paper


class BadSheet(ValueError):
    """Shown to the person uploading."""


def crosscut_buildsheet(shed, order_date=None, *, for_release=False) -> BytesIO:
    """``order_date`` is printed when the shed has none yet."""
    layout = (
        BuildsheetLayout.objects.filter(is_default=True).order_by("-updated_at").first()
    )
    sheet = Buildsheet(shed, layout=layout)
    sheet.default_order_date = order_date
    return sheet.generate(for_release=for_release)


def current_sheets(shed):
    """Sheets in use, without loading the files."""
    return list(
        ShedSheet.objects.filter(shed=shed, removed_at__isnull=True)
        .select_related("uploaded_by", "gap")
        .defer("pdf")
    )


def _photo_page(data) -> bytes:
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise BadSheet("Choose a PDF, or a JPEG or PNG photo.") from error
    turned = image.width > image.height
    image.thumbnail(PHOTO_PIXELS[::-1] if turned else PHOTO_PIXELS)
    picture = BytesIO()
    image.save(picture, "JPEG", quality=82)
    picture.seek(0)
    size = letter[::-1] if turned else letter
    page = BytesIO()
    pdf = canvas.Canvas(page, pagesize=size)
    pdf.drawImage(
        ImageReader(picture),
        18,
        18,
        size[0] - 36,
        size[1] - 36,
        preserveAspectRatio=True,
    )
    pdf.save()
    return page.getvalue()


def read_sheet(upload) -> tuple[bytes, int]:
    """Check an upload and return it as a clean PDF with its page count."""
    if upload.size > MAX_UPLOAD_BYTES:
        raise BadSheet("That file is over 20 MB. Scan it at a lower quality.")
    data = upload.read()
    if not data.lstrip()[:5] == b"%PDF-":
        data = _photo_page(data)
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise BadSheet(
                "That PDF is locked with a password. Upload an unlocked copy."
            )
        count = len(reader.pages)
        if not 1 <= count <= MAX_PAGES:
            raise BadSheet(f"Upload between 1 and {MAX_PAGES} pages.")
        # Copying only the pages leaves behind scripts and attached files. Markings
        # stay: a drawing made on a tablet is often saved as annotations.
        writer = PdfWriter()
        for page in reader.pages:
            page.pop("/AA", None)
            for mark in page.get("/Annots") or []:
                mark = mark.get_object()
                mark.pop("/A", None)
                mark.pop("/AA", None)
            writer.add_page(page)
        output = BytesIO()
        writer.write(output)
    except BadSheet:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise BadSheet(
            "That PDF could not be read. Print it to a new PDF and try again."
        ) from error
    if output.tell() > MAX_STORED_BYTES:
        raise BadSheet(
            "That file is too big to keep. Scan it at 200 dpi or in black and white."
        )
    return output.getvalue(), count


def final_buildsheet(shed, order_date=None, *, for_release=False) -> BytesIO:
    """What the shop should build from."""
    sheets = list(ShedSheet.objects.filter(shed=shed, removed_at__isnull=True))
    own = [sheet for sheet in sheets if sheet.kind == ShedSheet.Kind.REPLACE]
    extra = [sheet for sheet in sheets if sheet.kind == ShedSheet.Kind.EXTRA]
    first = (
        BytesIO(bytes(own[-1].pdf))
        if own
        else crosscut_buildsheet(shed, order_date, for_release=for_release)
    )
    if not extra:
        return first
    return join_pdfs([first, *(BytesIO(bytes(sheet.pdf)) for sheet in extra)])


def join_pdfs(files) -> BytesIO:
    """One PDF. Sheets share one copy of the scanned background, which is 2 MB each."""
    writer = PdfWriter()
    for file in files:
        for page in PdfReader(file).pages:
            writer.add_page(page)
    writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    output = BytesIO()
    writer.write(output)
    output.seek(0)
    return output


def load_buildsheets(sheds) -> BytesIO:
    """Every shed's final buildsheet in one PDF, so a load stays together on paper."""
    return join_pdfs([final_buildsheet(shed) for shed in sheds])
