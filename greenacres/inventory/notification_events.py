"""Inventory events for the shared notification system (issue #590)."""

from django.template.loader import render_to_string
from notifications.events import (
    EventDefinition,
    MessageTemplate,
    RenderedMessage,
    register,
)

SHED_SOLD = "shed_sold"
SHED_SOLD_TEMPLATE = "shed_sold.internal"
LOAD_ORDER = "load_order"
LOAD_ORDER_TEMPLATE = "load_order.manufacturer"
LOAD_ORDER_RULE = "load-order"


def _render_shed_sold(event):
    from inventory.models import build_sold_email_context, build_sold_email_text
    from inventory.services.operational_notifications import _sold_shed_email_subject

    shed = event.data["shed"]
    context = build_sold_email_context(shed)
    return RenderedMessage(
        subject=_sold_shed_email_subject(shed),
        body=build_sold_email_text(context),
        html_body=render_to_string("emails/sold_shed.html", context),
    )


# Raised only by the Sold button (inventory.views.sell_shed) and by an admin's
# deliberate resend. Receiving a pre-sold shed, imports and plain edits also set
# status to Sold; they do not raise it, and never did.
register(
    EventDefinition(
        key=SHED_SOLD,
        label="Shed sold",
        description="Staff marked a shed sold with the Sold button.",
        log_label="CrossCut sold-shed SMTP email",
        noun="sold-shed",
        templates={
            SHED_SOLD_TEMPLATE: MessageTemplate(
                key=SHED_SOLD_TEMPLATE,
                label="Internal sale notice",
                audience="internal",
                fields=(
                    "serial",
                    "customer_code",
                    "size",
                    "style",
                    "colors",
                    "website_url",
                    "website_image_url",
                ),
                render=_render_shed_sold,
            )
        },
    )
)


def _render_load_order(event):
    from inventory.services.order_release import order_message

    return order_message(event.data["release"])


# Raised only by the Order button on a released load. Releasing a packet, marking a
# load ordered by hand and changing dates never raise it.
register(
    EventDefinition(
        key=LOAD_ORDER,
        label="Order sent to shed manufacturer",
        description="Staff ordered a released load.",
        log_label="CrossCut shed order email",
        noun="shed order",
        templates={
            LOAD_ORDER_TEMPLATE: MessageTemplate(
                key=LOAD_ORDER_TEMPLATE,
                label="Buildsheet packet",
                audience="manufacturer",
                fields=(
                    "load_number",
                    "pickup_date",
                    "serial",
                    "size",
                    "style",
                    "shop_note",
                    "buildsheets",
                ),
                render=_render_load_order,
            )
        },
    )
)
