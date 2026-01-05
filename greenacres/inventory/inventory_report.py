# file: inventory/inventory_report.py
from io import BytesIO

from inventory.models import Shed
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle


class InventoryReport:
    def __init__(self, sheds_queryset):
        self.sheds = sheds_queryset
        self.buffer = BytesIO()

    def generate(self):
        doc = SimpleDocTemplate(
            self.buffer,
            pagesize=landscape(letter),
            leftMargin=30,
            rightMargin=30,
            topMargin=30,
            bottomMargin=30,
        )

        styles = getSampleStyleSheet()
        elements = []

        # --- Title ---
        title = Paragraph("<b>Inventory Report</b>", styles["Title"])
        elements.append(title)

        # --- Table Data ---
        data = [
            [
                "Serial",
                "Size",
                "Style",
                "Siding",
                "Trim",
                "Roof",
                "Status",
                "Order Date",
                "Pickup Date",
            ]
        ]

        for shed in self.sheds.order_by("status", "width", "length"):
            data.append(
                [
                    shed.serial,
                    f"{shed.width}x{shed.length}",
                    shed.get_style_display(),
                    (
                        shed.get_siding_color_display()
                        if hasattr(shed, "get_siding_color_display")
                        else shed.siding_color
                    ),
                    (
                        shed.get_trim_color_display()
                        if hasattr(shed, "get_trim_color_display")
                        else shed.trim_color
                    ),
                    (
                        shed.get_roofing_color_display()
                        if hasattr(shed, "get_roofing_color_display")
                        else shed.roofing_color
                    ),
                    shed.get_status_display(),
                    shed.order_date.strftime("%m/%d/%Y") if shed.order_date else "",
                    shed.pickup_date.strftime("%m/%d/%Y") if shed.pickup_date else "",
                ]
            )

        # --- Table Styling ---
        table = Table(data, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ]
            )
        )

        elements.append(table)

        # --- Build PDF ---
        doc.build(elements)
        self.buffer.seek(0)
        return self.buffer
