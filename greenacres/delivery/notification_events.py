"""Delivery events for the shared notification system."""

from notifications.events import EventDefinition, MessageTemplate, register

LOAD_ORDERED = "load_ordered"
LOAD_ORDERED_TEMPLATE = "load_ordered.driver"
LOAD_ORDERED_RULE = "load-ordered"


def _render_load_ordered(event):
    from delivery.services.load_ordered_email import render_load_ordered_message

    return render_load_ordered_message(event.data["load"])


# Raised only when staff press Send on the preview page. Ordering a load,
# changing its dates and opening the preview never raise it.
register(
    EventDefinition(
        key=LOAD_ORDERED,
        label="Load ordered",
        description="Staff sent the driver summary for an ordered load.",
        log_label="CrossCut load-ordered email",
        noun="load-ordered",
        templates={
            LOAD_ORDERED_TEMPLATE: MessageTemplate(
                key=LOAD_ORDERED_TEMPLATE,
                label="Driver load summary",
                audience="logistics",
                fields=(
                    "load_number",
                    "pickup_date",
                    "width",
                    "length",
                    "load_notes",
                    "trailer_image",
                    "customer_code",
                    "serial",
                    "style",
                    "trim_level",
                    "size",
                    "notes",
                    "extra_load_items",
                ),
                render=_render_load_ordered,
            )
        },
    )
)
