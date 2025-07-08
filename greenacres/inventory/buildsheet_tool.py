from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import red, blue, green, white, black, yellow, orange, red


class Buildsheet:

    def __init__(self):
        """
        """
        self.buffer = BytesIO()

    def _import_t111_buildsheet(self):
        """

        :return:
        """
        self.c = canvas.Canvas(self.buffer, "greenacres/inventory/T1-11 Build Sheet - Lantz_page-0001.jpg"  )
        self.c.save()
        self.buffer.seek(0)
        return self.buffer
