"""Driver-facing summary of an ordered load (issue #651).

The preview and the sent email come from the same function, so staff approve what
is actually sent. Only the logistics fields named in the issue are included: no
checklists, calendar text, prices or customer contact details.
"""

from __future__ import annotations

import base64
import hashlib

from delivery.notification_events import LOAD_ORDERED, LOAD_ORDERED_RULE
from delivery.services.load_image import render_load_image
from delivery.services.load_summary import load_footprint
from django.db.models import Q
from django.template.loader import render_to_string
from inventory.models import NotificationDelivery, Shed
from notifications.dispatch import deliver
from notifications.events import Event, InlineImage, RenderedMessage
from notifications.models import NotificationRule

IMAGE_CID = "trailer-plan@crosscut"


def load_ordered_rule():
    return (
        NotificationRule.objects.filter(slug=LOAD_ORDERED_RULE, event_type=LOAD_ORDERED)
        .select_related("recipient_list", "optional_recipient_list")
        .first()
    )


def _positions(visualization):
    return {
        (box["kind"], box["id"]): f"{prefix}{number}"
        for deck, prefix in zip(visualization["decks"], ("T", "L"))
        for number, box in enumerate(deck["boxes"], 1)
    }


def _position_rank(position):
    """Hitch to rear: top deck, then lower deck, then everything not on a deck."""
    if not position:
        return (2, 0)
    return (0 if position[0] == "T" else 1, int(position[1:]))


def _text(value):
    return (value or "").strip()


def _shed_rows(load, positions):
    rows = []
    sheds = (
        Shed.objects.filter(Q(load=load) | Q(contained_in_shed__load=load))
        .select_related("contained_in_shed")
        .prefetch_related("options")
        .distinct()
    )
    for shed in sheds:
        position = positions.get(("shed", shed.pk))
        host = shed.contained_in_shed
        if host is not None:
            placement = f"Inside {host.serial}"
        elif position is None:
            placement = "Not placed on the trailer plan"
        else:
            placement = ""
        style = shed._get_FIELD_display(shed._meta.get_field("style"))
        size = f"{shed.width} × {shed.length} ft"
        if shed.is_kit:
            size += " · KIT"
            if shed.kit_width or shed.kit_length:
                size += (
                    f", ships as {shed.kit_width or shed.width} × "
                    f"{shed.kit_length or shed.length} ft"
                )
        rows.append(
            {
                "serial": shed.serial or f"Shed {shed.pk}",
                "customer": _text(shed.customer_code) or "Not set",
                "style": f"{'Deluxe' if shed.NED else 'Signature'} {style}",
                "size": size,
                "notes": _text(shed.notes),
                "placement": placement,
                "rank": (*_position_rank(position), shed.pk),
            }
        )
    return sorted(rows, key=lambda row: row["rank"])


def _extra_rows(load, positions):
    rows = []
    items = load.extra_load_items.filter(cancelled=False).prefetch_related(
        "contained_in_sheds"
    )
    for item in items:
        hosts = [host.serial for host in item.contained_in_sheds.all()]
        position = positions.get(("extra item", item.pk))
        if hosts:
            placement = "Inside " + ", ".join(sorted(hosts))
        elif position:
            placement = (
                f"On the {'top' if position[0] == 'T' else 'lower'} deck ({position})"
            )
        elif item.is_received:
            placement = "Already received"
        else:
            placement = "Not placed"
        width, length = _text(item.width), _text(item.length)
        if width and length:
            size = f"{width} × {length} ft"
        elif length:
            size = f"{length} ft long"
        elif width:
            size = f"{width} ft wide"
        else:
            size = ""
        rows.append(
            {
                "name": item.name,
                "serial": _text(item.serial),
                "size": size,
                "notes": _text(item.notes),
                "placement": placement,
                "rank": (*_position_rank(position), item.pk),
            }
        )
    return sorted(rows, key=lambda row: row["rank"])


def render_load_ordered_message(load, *, picture=None) -> RenderedMessage:
    """``picture`` is the browser's JPEG of the real sheds. Without it, the schematic."""
    from delivery.views import _build_review_plan

    *_, visualization = _build_review_plan(load)
    width, length = load_footprint(load)
    positions = _positions(visualization)
    label = f"Load {load.year}-{load.load_number}"
    context = {
        "label": label,
        "pickup_date": load.pickup_date,
        "width": width,
        "length": length,
        "notes": _text(load.notes),
        "sheds": _shed_rows(load, positions),
        "extras": _extra_rows(load, positions),
        "unplaced": visualization["unplaced"],
        "image_cid": IMAGE_CID,
    }
    pickup = f"{load.pickup_date:%b %d, %Y}" if load.pickup_date else "pickup not set"
    return RenderedMessage(
        subject=f"{label} ordered: {pickup}",
        body=render_to_string("emails/load_ordered.txt", context).strip() + "\n",
        html_body=render_to_string("emails/load_ordered.html", context),
        images=(
            InlineImage(
                cid=IMAGE_CID,
                filename=f"Load-{load.year}-{load.load_number}-trailer-plan."
                + ("jpg" if picture else "png"),
                content=picture or render_load_image(visualization, label),
                subtype="jpeg" if picture else "png",
            ),
        ),
    )


def preview_html(message: RenderedMessage) -> str:
    """The sent HTML with its attached picture readable by a browser."""
    html = message.html_body
    for image in message.images:
        data = base64.b64encode(image.content).decode()
        html = html.replace(
            f"cid:{image.cid}", f"data:image/{image.subtype};base64,{data}"
        )
    return html


def message_fingerprint(message: RenderedMessage, always, optional) -> str:
    """Changes when the content, the picture or either saved list changes."""
    digest = hashlib.sha256()
    for part in (
        message.subject,
        message.body,
        message.html_body,
        *always,
        "|",
        *optional,
    ):
        digest.update(part.encode() + b"\0")
    for image in message.images:
        digest.update(image.content)
    return digest.hexdigest()


def load_email_history(load):
    return NotificationDelivery.objects.filter(
        event_type=LOAD_ORDERED, event_key__startswith=f"load_ordered:{load.pk}:"
    ).select_related("actor")


def send_load_ordered_email(load, *, user, rule, message, optional, after_delivery):
    """Send once for the history the person saw.

    ``after_delivery`` is the newest delivery shown on their preview (0 for none).
    Everyone who saw the same history gets the same occurrence key, so two tabs,
    two people or a double click can produce only one email.
    """
    event = Event(
        type=LOAD_ORDERED,
        key=f"load_ordered:{load.pk}:{after_delivery}",
        actor=user,
        data={"load": load},
        audit={
            "load_id": load.pk,
            "load": f"{load.year}-{load.load_number}",
            "optional_recipients": list(optional),
        },
    )
    return deliver(event, rule, extra_recipients=optional, message=message)
