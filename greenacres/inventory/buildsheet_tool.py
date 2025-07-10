from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import red, blue, green, white, black, yellow, orange, red

item_x_values = {
    "siding": 877,
    "trim": 1001,
    "shutters": 1125,
    "doors": 1250,
    "window_trim": 1375,
}

color_y_values = {
    "Avoc": 2455,
    "BRed": 2385,
    "Black": 2315,
    "BSkin": 2245,
    "BuSla": 2175,
    "Brown": 2110,
    "LGray": 2045,
    "Clay": 1972,
    "DGray": 1905,
    "IrOre": 1830,
    "NWhi": 1760,
    "SStne": 1695,
    "TGree": 1625,
    "wedgewood_blue": 1555,
    "Whi": 1485,
}

def draw_color(color, item):
    """
    :param color: e.g. white, avocado, or black
    :param item: e.g. siding, trim, or shutters
    :return: x y coordinates

    Converts names of colors and items into coordinates to draw in the table.
    """
    print("X Value: ", item_x_values[item])
    print("Y Value", color_y_values[color])
    return item_x_values[item], color_y_values[color]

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

def format_dates(date):
    formatted_date = date.strftime("%m/%d/%Y")
    return formatted_date
