"""What load emails can contain. Used by the email builder (docs/email-builder.md)."""

from __future__ import annotations

from types import SimpleNamespace

from delivery.services.load_summary import load_footprint
from delivery.services.loading_brief import (
    LOADING_BRIEF,
    brief_attachment,
    brief_filename,
    driver_person,
    load_label,
)
from inventory.models import TruckLoad
from inventory.notification_events import LOAD_ORDER
from notifications.content import EmailSource, FillIn, Part, Rows, register_source
from notifications.email_models import PersonCategory
from notifications.events import Attachment


def _date(value):
    return f"{value:%B} {value.day}, {value.year}" if value else "not set"


def _count(load):
    from inventory.services.order_readiness import load_sheds

    count = load_sheds(load).count()
    return f"{count} shed{'' if count == 1 else 's'}"


LOAD_FILL_INS = {
    "load_number": FillIn(
        "Load number", lambda d: f"{d['load'].year}-{d['load'].load_number}"
    ),
    "pickup_date": FillIn("Pickup date", lambda d: _date(d["load"].pickup_date)),
    "shed_count": FillIn("Number of sheds", lambda d: _count(d["load"])),
    "driver": FillIn(
        "Driver",
        lambda d: d["load"].driver.display_name if d["load"].driver_id else "not set",
    ),
    "load_width": FillIn("Load width", lambda d: f"{load_footprint(d['load'])[0]} ft"),
    "load_length": FillIn(
        "Load length", lambda d: f"{load_footprint(d['load'])[1]} ft"
    ),
    "load_notes": FillIn("Load notes", lambda d: d["load"].notes),
}


def _shed_details(data):
    from delivery.services.load_ordered_email import _positions, _shed_rows
    from delivery.views import _build_review_plan

    positions = _positions(_build_review_plan(data["load"])[-1])
    return Rows(
        tuple(
            (
                row["serial"],
                tuple(
                    line
                    for line in (
                        f"Customer ID: {row['customer']}",
                        f"{row['size']}, {row['style']}",
                        row["placement"],
                        f"Notes: {row['notes']}" if row["notes"] else "",
                    )
                    if line
                ),
            )
            for row in _shed_rows(data["load"], positions)
        )
    )


def _shed_list(data):
    release = data.get("release")
    if release is None:
        from inventory.services.order_release import load_contents

        contents = load_contents(data["load"])
    else:
        contents = release.contents
    return Rows(
        tuple(
            (
                f"{row['serial']}: {row['size']} {row['style']}"
                + (f" ({row['status'].lower()})" if row.get("status") else ""),
                (),
            )
            for row in contents
        )
    )


def _extras(data):
    items = data["load"].extra_load_items.filter(cancelled=False)
    return Rows(
        tuple(
            (
                f"{item.name} {item.serial or ''}".strip(),
                (f"Notes: {item.notes}",) if item.notes else (),
            )
            for item in items
        )
    )


def _shade_structures(data):
    return Rows(tuple((str(item), ()) for item in data["load"].shade_structures.all()))


LOAD_PARTS = {
    "loading_brief": Part(
        "Loading Brief (PDF)",
        "The Loading Guide for the trailer plan as it is when the email is sent.",
        lambda d: brief_attachment(d["load"]),
        filename=lambda d: brief_filename(d["load"]),
    ),
    "shed_list": Part("Shed list", "Serial, size and style of each shed.", _shed_list),
    "shed_details": Part(
        "Shed details",
        "Each shed with its customer ID, size, style and notes.",
        _shed_details,
    ),
    "extra_items": Part("Extra load items", "Everything else on the load.", _extras),
    "shade_structures": Part(
        "Shade structures",
        "Shade structures on the load. The buildsheets do not cover them.",
        _shade_structures,
    ),
}


def _latest_load():
    loads = TruckLoad.objects.select_related("driver").order_by("-year", "-load_number")
    return loads.filter(shed__isnull=False).first() or loads.first()


def _brief_check(sections, slugs):
    # The driver is not in a category, so only sections for everyone reach them.
    if any(part == "loading_brief" and everyone for part, _, everyone in sections):
        return []
    return ["The driver has to get the Loading Brief PDF. Set it to Everyone."]


def _load_sample():
    load = _latest_load()
    return {"load": load} if load else None


register_source(
    EmailSource(
        event=LOADING_BRIEF,
        label="Loading Brief for a driver",
        description="Goes to the load's driver shortly before pickup, and to any categories you add.",
        fill_ins=LOAD_FILL_INS,
        parts=LOAD_PARTS,
        sample=_load_sample,
        direct=lambda data: [p] if (p := driver_person(data["load"])) else [],
        direct_label="The load's driver",
        check=_brief_check,
    )
)


def _order_sample():
    from inventory.models import LoadRelease
    from inventory.services.order_release import load_contents

    release = LoadRelease.objects.select_related("load__driver").first()
    if release:
        return {"load": release.load, "release": release}
    load = _latest_load()
    if load is None:
        return None
    contents = [{**row, "status": ""} for row in load_contents(load)]
    fake = SimpleNamespace(
        load=load, revision=0, shop_note="", removed=[], contents=contents
    )
    return {"load": load, "release": fake}


def packet_filename(data):
    revision = data["release"].revision
    suffix = f" revision {revision}" if revision else ""
    return f"{load_label(data['load'])} buildsheets{suffix}.pdf"


def _packet(data):
    from inventory.services.order_documents import load_buildsheets
    from inventory.services.order_readiness import load_sheds
    from inventory.services.order_release import packet_bytes

    release = data["release"]
    if hasattr(release, "file_name"):
        content = packet_bytes(release)
    else:  # a test email before anything has been released
        content = load_buildsheets(load_sheds(data["load"])).getvalue()
    return Attachment(packet_filename(data), content, "application/pdf")


def _revision_notice(data):
    """Goes with the buildsheets no matter how the email is laid out."""
    release = data["release"]
    lines = []
    if release.revision:
        lines.append(
            f"REVISION {release.revision}. This replaces every earlier sheet for this "
            "load. Please throw the old ones away."
        )
        if release.shop_note:
            lines.append(f"What changed: {release.shop_note}")
    if release.removed:
        lines.append(
            f"No longer on this load: {', '.join(release.removed)}. "
            "Please call before building."
        )
    return "\n".join(lines)


def _order_note(data):
    # On a revision the note says what changed, and travels with the buildsheets.
    release = data["release"]
    if release.revision or not release.shop_note:
        return Rows()
    return Rows(((release.shop_note, ()),))


def _order_check(sections, slugs):
    shop = PersonCategory.SHOP
    if any(part == "buildsheets" and shop in reach for part, reach, _ in sections):
        return []
    return ["The Shop has to get the buildsheets, or the load cannot be ordered."]


register_source(
    EmailSource(
        event=LOAD_ORDER,
        label="Load ordered from the shop",
        description="Sent when you press Order this load on a released packet.",
        fill_ins=LOAD_FILL_INS,
        parts={
            "buildsheets": Part(
                "Buildsheets (PDF)",
                "The released packet. A revision always says so, and what changed.",
                _packet,
                filename=packet_filename,
                notice=_revision_notice,
            ),
            "order_note": Part(
                "Note", "The note typed when the packet was released.", _order_note
            ),
            **LOAD_PARTS,
        },
        sample=_order_sample,
        subject_prefix=lambda d: (
            f"REVISION {d['release'].revision}: " if d["release"].revision else ""
        ),
        check=_order_check,
    )
)
