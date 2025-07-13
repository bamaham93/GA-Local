from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import red, blue, green, white, black, yellow, orange, red
from .models import Shed
import os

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

option_coords_painted = {
    "NED": (345, 1135),
    "PT Floor": (200, 1405),
    "X-Skid": (200, 1325),
    "Diamond Plate Sill": (200, 1265),
    "Gable": (270, 975),
    "Side": (390, 975),
    "Both": (510, 975),
}


def draw_color(color, item):
    """
    :param color: e.g. white, avocado, or black
    :param item: e.g. siding, trim, or shutters
    :return: x y coordinates

    Converts names of colors and items into coordinates to draw in the table.
    """
    # print("X Value: ", item_x_values[item])
    # print("Y Value", color_y_values[color])
    return item_x_values[item], color_y_values[color]


class Buildsheet:
    option_coords_painted = {
        "MBarn": (230, 2650, 225, 65),
        "CC": (205, 2590, 200, 65),
        "CGar": (220, 2590, 200, 100),
        "AFram": (200, 2530, 175, 65),
        "AGar": (200, 2530, 175, 65),
        "Quak": (185, 2475, 150, 65),
        "DBarn": (185, 2365, 150, 65),
        "DBGar": (185, 2365, 150, 65),
        "Class": (185, 2310, 150, 65),
        "Prov": (200, 2255, 200, 65),
        "M": (200, 2200, 200, 65),
        "DWGar": (220, 2150, 250, 65),
        "stu": (),
        "NED": (240, 2000, 400, 125),
        "Std Floor": (220, 1585, 200, 75),
        "PT Floor": (220, 1510, 200, 75),
        # "Side": (390, 975, 80, 30),
        "J12": (240, 1425, 325, 75),  # Joists 12 inches on-center
        "J8": (240, 1350, 325, 75),  # Joists 8 inches on-center
        "metal_corners": (785, 1267, 150, 75),
        "perma_corners": (1060, 1267, 150, 75),
        "ned_corners": (1333, 1267, 150, 75),
        "tech_shield": (),
        "kit": (),
        "DBla": (2120, 2380, 150, 65),
        "DBro": (2180, 2230, 260, 65),
        "CGray": (2200, 2615, 290, 65),
        "DGray": (2160, 2540, 200, 65),
        "Gree": (2120, 2305, 200, 65),
        "WWood": (2200, 2150, 290, 75),
        "Cedar": (2125, 2460, 175, 65),
    }

    def __init__(self, shed: Shed):
        self.shed = shed
        self.buffer = BytesIO()

        image_path = os.path.join("greenacres/inventory/T1-11 Build Sheet - Lantz_page-0001.jpg")
        self.image_path = image_path
        self.img = ImageReader(image_path)

    def circle_option(self, c, item):
        data = self.option_coords_painted.get(item)
        if not data:
            print(f"[Buildsheet] Missing coordinates for: {item}")
            return

        if len(data) == 4:
            x, y, width, height = data
        else:
            x, y = data
            width, height = 90, 35  # default if size isn't specified

        x1, y1 = x - width // 2, y - height // 2
        x2, y2 = x + width // 2, y + height // 2
        c.setStrokeColor(black)
        c.setLineWidth(10)
        c.ellipse(x1, y1, x2, y2)

    def generate(self):

        shed = self.shed
        width, height = (2478, 3228)

        c = canvas.Canvas(self.buffer, pagesize=(width, height))
        c.drawImage(self.img, 0, 0, width=width, height=height)

        # Debug where we're trying to circle
        # self.debug_dot(c, 240, 2000, label="NED")
        # self.debug_dot(c, 230, 2650, label="PMB")
        # self.debug_dot(c, 220, 2590, label="Cape Cod")
        # self.debug_dot(c, 200, 2530, label="A-Frame")
        # self.debug_dot(c, 200, 2475, label="Quaker")
        # self.debug_dot(c, 190, 2365, label="DHB")
        # self.debug_dot(c, 190, 2310, label="Classic")
        # self.debug_dot(c, 220, 2200, label="Monterey")
        # self.debug_dot(c, 240, 2150, label="DWG")
        # self.debug_dot(c, 240, 1425, label="J12")
        # self.debug_dot(c, 240, 1350, label="J8")
        # self.debug_dot(c, 1333, 1267, label="NED_Corners")
        # self.debug_dot(c, 2200, 2610, label="Char Gray")
        # self.debug_dot(c, 2160, 2540, label="Dual Gray")
        # self.debug_dot(c, 2125, 2460, label="Cedar")
        # self.debug_dot(c, 2120, 2380, label="Dual Black")
        # self.debug_dot(c, 2120, 2305, label="Green")
        # self.debug_dot(c, 2160, 2230, label="Dual Brown")
        # self.debug_dot(c, 2200, 2150, label="Weatherwood")
        # self.debug_dot(c, 2180, 2060, label="Tarpaper")
        # self.debug_dot(c, 2150, 1870, label="sor4")
        # self.debug_dot(c, 2150, 1780, label="sor5")
        # self.debug_dot(c, 2150, 1695, label="sor6")
        # self.debug_dot(c, 2180, 1620, label="sor8")
        # self.debug_dot(c, 2180, 1135, label="ned_door")

        c.setFont("Helvetica", 50)

        if shed.load:
            c.drawString(1420, 3025, f"{shed.load.load_number}")

        if shed.order_date:
            c.drawString(1900, 3025, shed.order_date.strftime("%m/%d/%Y"))

        c.setFillColor(white)
        c.rect(1802, 2922, 500, 75, 0, 1)
        c.setFillColor(black)

        if shed.pickup_date:
            c.drawString(1175, 2930, shed.pickup_date.strftime("%m/%d/%Y"))

        c.drawString(1825, 2925, shed.serial)
        c.drawString(1175, 2760, shed.customer_code or "")
        c.drawString(1175, 2680, f"{shed.width}x{shed.length}")

        if shed.reviewer_1_initials:
            c.drawString(1700, 2840, f"{shed.reviewer_1_initials}")
        if shed.reviewer_2_initials:
            c.drawString(2175, 2840, f"{shed.reviewer_2_initials}")

        # --- Color Selections ---
        if shed.siding_color:
            c.rect(*draw_color(shed.siding_color, 'siding'), 120, 70, 0, 1)
        if shed.trim_color:
            c.rect(*draw_color(shed.trim_color, 'trim'), 120, 70, 0, 1)
        if shed.shutter_color:
            c.rect(*draw_color(shed.shutter_color, 'shutters'), 120, 70, 0, 1)
        if shed.door_color:
            c.rect(*draw_color(shed.door_color, 'doors'), 120, 70, 0, 1)
        if shed.trim_color:  # For window trim (to be revised later)
            c.rect(*draw_color(shed.trim_color, 'window_trim'), 120, 70, 0, 1)

        # --- Option Circles ---
        if shed.NED:
            self.circle_option(c, "NED")
            self.circle_option(c, "ned_corners")
        # Assumes Standard Floor
        self.circle_option(c, "Std Floor")
        # self.circle_option(c, "PT Floor")
        # self.circle_option(c, "J12")
        # self.circle_option(c, "J8")

        self.circle_option(c, shed.style)
        self.circle_option(c, shed.roofing_color)

        # if shed.door_location:
        #     self.circle_option(c, shed.door_location.capitalize())

        c.showPage()
        c.save()
        self.buffer.seek(0)
        return self.buffer

    def debug_dot(self, c, x, y, color=red, label=""):
        c.setFillColor(color)
        c.circle(x, y, 6, fill=True)
        if label:
            c.setFillColor(black)
            c.setFont("Helvetica", 10)
            c.drawString(x + 8, y - 3, label)


def format_dates(date):
    formatted_date = date.strftime("%m/%d/%Y")
    return formatted_date
