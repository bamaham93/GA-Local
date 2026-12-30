"""What a sold-shed email can contain. Used by the email builder."""

from inventory.models import Shed
from inventory.notification_events import SHED_SOLD
from notifications.content import EmailSource, FillIn, Part, Rows, register_source


def _details(data):
    from inventory.models import build_sold_email_context

    facts = build_sold_email_context(data["shed"])
    lines = [
        f"Customer ID: {facts['customer_code']}",
        *(f"{label}: {value}" for label, value in facts["color_rows"]),
        f"Website: {facts['website_url'] or 'Not on website'}",
    ]
    return Rows(((f"{facts['serial_number']}: {facts['size_style']}", tuple(lines)),))


def _sample():
    sheds = Shed.objects.order_by("-pk")
    shed = sheds.filter(status=Shed.Status.SOLD).first() or sheds.first()
    return {"shed": shed} if shed else None


register_source(
    EmailSource(
        event=SHED_SOLD,
        label="Shed sold",
        description=(
            "Sent by the Sold button, at once and without a preview. The original "
            "sold-shed email also goes out until you turn off its rule in the admin."
        ),
        fill_ins={
            "serial": FillIn("Serial", lambda d: d["shed"].serial),
            "customer_id": FillIn("Customer ID", lambda d: d["shed"].customer_code),
            "size": FillIn("Size", lambda d: f"{d['shed'].width} x {d['shed'].length}"),
            "style": FillIn("Style", lambda d: d["shed"].get_style_display()),
            "website_link": FillIn("Website link", lambda d: d["shed"].website_url),
        },
        parts={
            "sale_details": Part(
                "Sale details",
                "Serial, size, style, colors and website link.",
                _details,
            )
        },
        sample=_sample,
    )
)
