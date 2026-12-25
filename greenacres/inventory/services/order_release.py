"""Release a load's buildsheets, then order from the released packet (#686).

Two separate steps. ``release_load`` records the packet and nothing else.
``order_release`` emails that exact packet and marks the load ordered. Marking a load
ordered by hand still works and needs neither.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from delivery.services.load_ordering import mark_load_ordered
from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone
from inventory.models import (
    LoadRelease,
    NotificationDelivery,
    Shed,
    TruckLoad,
)
from inventory.notification_events import LOAD_ORDER, LOAD_ORDER_RULE
from inventory.services.order_documents import (
    current_sheets,
    final_buildsheet,
    join_pdfs,
)
from inventory.services.order_readiness import (
    load_readiness,
    load_sheds,
    shed_readiness,
)
from inventory.services.order_spec import spec_fingerprint
from notifications.dispatch import deliver
from notifications.events import Attachment, Event, RenderedMessage
from notifications.models import NotificationRule
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

logger = logging.getLogger(__name__)
Status = NotificationDelivery.Status
MAYBE_SENT = (Status.SENT, Status.SENDING, Status.UNCERTAIN)
# The site's clock is UTC. The date on an order is the store's date.
STORE_TIME = ZoneInfo("America/New_York")


class PacketMissing(Exception):
    """The saved PDF is gone or is not the one that was released."""


def store_today():
    return timezone.localdate(timezone=STORE_TIME)


def load_label(load):
    return f"Load {load.year}-{load.load_number}"


def load_contents(load, sheds=None) -> list[dict]:
    """What each shed's paper depends on. Trailer, driver and deck plans do not count."""
    rows = []
    for shed in load_sheds(load) if sheds is None else sheds:
        facts = [
            spec_fingerprint(shed),
            [sheet.pk for sheet in current_sheets(shed)],
            load.year,
            load.load_number,
            str(shed.pickup_date or ""),
        ]
        # get_style_display() adds Deluxe by itself.
        style = shed._get_FIELD_display(shed._meta.get_field("style"))
        rows.append(
            {
                "shed_id": shed.pk,
                "serial": shed.serial or f"Shed {shed.pk}",
                "size": f"{shed.width} x {shed.length}",
                "style": f"{'Deluxe' if shed.NED else 'Signature'} {style}",
                "key": hashlib.sha256(json.dumps(facts).encode()).hexdigest(),
            }
        )
    return rows


def contents_fingerprint(contents):
    keys = sorted([row["shed_id"], row["key"]] for row in contents)
    return hashlib.sha256(json.dumps(keys).encode()).hexdigest()


def differences(before, after):
    """(status by shed ID, serials taken off)."""
    old = {row["shed_id"]: row["key"] for row in before}
    status = {
        row["shed_id"]: (
            "New"
            if row["shed_id"] not in old
            else "Changed" if old[row["shed_id"]] != row["key"] else "Same"
        )
        for row in after
    }
    here = {row["shed_id"] for row in after}
    return status, [row["serial"] for row in before if row["shed_id"] not in here]


def open_problems(load):
    """Every readiness problem on the load and its sheds, noted or not."""
    from delivery.views import _build_review_plan

    groups = [(load_label(load), load_readiness(load, _build_review_plan(load)[-1]))]
    groups += [(shed.serial, shed_readiness(shed)) for shed in load_sheds(load)]
    return [
        {
            "subject": subject,
            "name": check.name,
            "detail": check.detail,
            "note": check.note.note if check.note else "",
        }
        for subject, readiness in groups
        for check in readiness.checks
        # The driver email's recipients have nothing to do with the shop's order.
        if (check.open or check.note) and check.key != "recipients"
    ]


def order_rule():
    return (
        NotificationRule.objects.filter(slug=LOAD_ORDER_RULE, event_type=LOAD_ORDER)
        .select_related("recipient_list", "optional_recipient_list")
        .first()
    )


def order_history(load):
    return NotificationDelivery.objects.filter(
        event_type=LOAD_ORDER, event_key__startswith=f"load_order:{load.pk}:"
    ).select_related("actor")


def ordered_baseline(load):
    """The release the shop may be working from, or None if nothing was ordered."""
    keys = order_history(load).filter(status__in=MAYBE_SENT)
    sent = {int(item.event_key.split(":")[2]) for item in keys}
    releases = list(load.releases.all())
    for release in releases:  # newest first
        if release.ordered_at or release.pk in sent:
            return release
    # Ordered the usual way: the newest packet is the likeliest one they have.
    return releases[0] if load.ordered and releases else None


def next_revision(load, baseline):
    """0 for a first order. Anything after that replaces paper the shop has."""
    if baseline:
        return baseline.revision + 1
    return 1 if load.ordered else 0


def _folder() -> Path:
    return Path(settings.ORDER_PACKET_DIR)


def packet_bytes(release) -> bytes:
    try:
        data = (_folder() / Path(release.file_name).name).read_bytes()
    except OSError as error:
        raise PacketMissing from error
    if hashlib.sha256(data).hexdigest() != release.sha256:
        raise PacketMissing
    return data


def _cover(load, rows, *, revision, removed, order_date, shop_note) -> BytesIO:
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=11, leading=15)
    big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=13)
    story = [Paragraph(f"Green Acres shed order: {load_label(load)}", styles["Title"])]
    compared = any(row["status"] for row in rows)
    if revision:
        notice = Table(
            [
                [
                    Paragraph(
                        f"REVISION {revision}. This replaces every earlier sheet for this load. "
                        "Please throw the old ones away.",
                        big,
                    )
                ]
            ],
            colWidths=[504],
        )
        notice.setStyle(
            TableStyle([("BOX", (0, 0), (-1, -1), 2, colors.black), ("PADDING", (0, 0), (-1, -1), 8)])
        )
        story += [notice, Spacer(1, 10)]
    count = len(rows)
    facts = [f"Ordered {order_date:%B %d, %Y}", f"{count} shed{'s' if count != 1 else ''}"]
    if load.pickup_date:
        facts.append(f"Pickup {load.pickup_date:%B %d, %Y}")
    story.append(Paragraph(" &nbsp;·&nbsp; ".join(facts), body))
    if shop_note:
        label = "What changed" if revision else "Note"
        text = escape(shop_note).replace("\n", "<br/>")
        story += [Spacer(1, 8), Paragraph(f"<b>{label}:</b> {text}", body)]
    if removed:
        story += [
            Spacer(1, 8),
            Paragraph(
                f"No longer on this load: {escape(', '.join(removed))}. "
                "Please call before building.",
                big,
            ),
        ]
    head = ["", "Serial", "Size", "Style", "Page"] + (["Status"] if compared else [])
    cells = [head]
    for number, row in enumerate(rows, 1):
        line = [number, row["serial"], row["size"], row["style"], row["page"]]
        cells.append(line + ([row["status"]] if compared else []))
    widths = [28, 90, 70, 200, 45] + ([70] if compared else [])
    table = Table(cells, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 11),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                *(
                    ("FONTNAME", (0, i), (-1, i), "Helvetica-Bold")
                    for i, row in enumerate(rows, 1)
                    if compared and row["status"] != "Same"
                ),
            ]
        )
    )
    story += [Spacer(1, 12), table]
    output = BytesIO()
    SimpleDocTemplate(
        output, pagesize=letter, title=f"{load_label(load)} order", margin=54
    ).build(story)
    output.seek(0)
    return output


def _pages(file):
    return len(PdfReader(file).pages)


def release_load(load, *, user, order_date, reason="", shop_note="", problems=()):
    """Record the packet. The caller has already checked that the page was current."""
    baseline = ordered_baseline(load)
    revision = next_revision(load, baseline)
    sheds = list(load_sheds(load))
    rows = load_contents(load, sheds)
    status, removed = differences(baseline.contents if baseline else [], rows)
    by_id = {shed.pk: shed for shed in sheds}
    for row in rows:
        row["status"] = status[row["shed_id"]] if baseline else ""
    if baseline:
        rows.sort(key=lambda row: row["status"] == "Same")  # changed ones on top
    files = [final_buildsheet(by_id[row["shed_id"]], order_date) for row in rows]
    counts = [_pages(file) for file in files]

    def cover(first):
        page = first
        for row, count in zip(rows, counts):
            row["page"], row["pages"] = page, count
            page += count
        return _cover(
            load,
            rows,
            revision=revision,
            removed=removed,
            order_date=order_date,
            shop_note=shop_note,
        )

    if contents_fingerprint(load_contents(load)) != contents_fingerprint(rows):
        raise RuntimeError("The load changed while its packet was being made.")
    front = cover(2)
    if (length := _pages(front)) > 1:
        front = cover(length + 1)
    data = join_pdfs([front, *files]).getvalue()
    name = f"load-{load.pk}-{uuid.uuid4().hex}.pdf"
    _folder().mkdir(mode=0o700, parents=True, exist_ok=True)
    path = _folder() / name
    path.write_bytes(data)
    try:
        with transaction.atomic():
            TruckLoad.objects.select_for_update().get(pk=load.pk)
            last = load.releases.aggregate(last=Max("number"))["last"] or 0
            return LoadRelease.objects.create(
                load=load,
                number=last + 1,
                revision=revision,
                order_date=order_date,
                contents=rows,
                fingerprint=contents_fingerprint(rows),
                removed=removed,
                problems=list(problems),
                reason=reason,
                shop_note=shop_note,
                file_name=name,
                sha256=hashlib.sha256(data).hexdigest(),
                pages=_pages(BytesIO(data)),
                released_by=user,
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise


def order_message(release, *, attach=True) -> RenderedMessage:
    load, revised = release.load, release.revision > 0
    count = len(release.contents)
    label = load_label(load)
    tag = f"REVISION {release.revision}: " if revised else ""
    lines = [
        f"{'Here is a revised order' if revised else 'Here is our order'} for {label}: "
        f"{count} shed{'s' if count != 1 else ''}. The buildsheets are attached as one PDF.",
        "",
    ]
    if revised:
        lines += [
            "This replaces every earlier sheet for this load. Please throw the old ones away.",
            "",
        ]
    if release.shop_note:
        lines += [f"{'What changed' if revised else 'Note'}: {release.shop_note}", ""]
    if release.removed:
        lines += [
            f"No longer on this load: {', '.join(release.removed)}. Please call before building.",
            "",
        ]
    for row in release.contents:
        mark = f" ({row['status'].lower()})" if row["status"] else ""
        lines.append(f"- {row['serial']}: {row['size']} {row['style']}{mark}")
    if load.pickup_date:
        lines += ["", f"Planned pickup: {load.pickup_date:%B %d, %Y}"]
    lines += ["", "Please reply to confirm you received this.", ""]
    suffix = f" revision {release.revision}" if revised else ""
    return RenderedMessage(
        subject=f"{tag}Green Acres shed order, {label}",
        body="\n".join(lines),
        attachments=(
            (
                Attachment(
                    filename=f"{label} buildsheets{suffix}.pdf",
                    content=packet_bytes(release),
                    mimetype="application/pdf",
                ),
            )
            if attach
            else ()
        ),
    )


def order_release(release, *, user, rule, optional, after_delivery):
    """Email the released packet once, then mark the load ordered.

    Nothing is marked unless the mail server accepted the message.
    """
    load = release.load
    event = Event(
        type=LOAD_ORDER,
        key=f"load_order:{load.pk}:{release.pk}:{after_delivery}",
        actor=user,
        data={"release": release},
        audit={
            "load_id": load.pk,
            "load": f"{load.year}-{load.load_number}",
            "release": release.number,
            "sha256": release.sha256,
        },
    )
    result = deliver(
        event, rule, extra_recipients=optional, message=order_message(release)
    )
    if result.accepted:
        with transaction.atomic():
            LoadRelease.objects.filter(pk=release.pk).update(
                ordered_at=timezone.now(), ordered_by=user
            )
            today = store_today()
            # A revision keeps the load's first order date. Sheds added since get today's.
            Shed.objects.filter(
                Q(load=load) | Q(contained_in_shed__load=load), order_date__isnull=True
            ).update(order_date=today)
            first = load.order_date if load.ordered else None
            mark_load_ordered(load, ordered_date=first or today, user=user)
    return result
