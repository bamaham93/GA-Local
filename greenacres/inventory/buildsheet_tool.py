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
    "avocado": 2455,
    "barn_red": 2385,
    "black": 2315,
    "buckskin": 2245,
    "burnished_slate": 2175,
    "brown": 2110,
    "cape_cod_gray": 2045,
    "clay": 1972,
    "dawn_gray": 1905,
    "iron_ore": 1830,
    "navajo_white": 1760,
    "sandstone": 1695,
    "turf_green": 1625,
    "wedgewood_blue": 1555,
    "white": 1485,
}

def draw_color(color, item):
    """
    :param color: e.g. white, avocado, or black
    :param item: e.g. siding, trim, or shutters
    :return: x y coordinates

    Converts names of colors and items into coordinates to draw in the table.
    """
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
