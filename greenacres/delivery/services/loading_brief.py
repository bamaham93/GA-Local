"""The Loading Brief: the Loading Guide PDF emailed to whoever hauls a load.

Some drivers get it when the load is ordered. Others get it shortly before pickup,
either when staff press Send or automatically (``LoadingBriefSettings``).

Only a browser can draw the real sheds, so its pictures are saved as files beside the
order packets and used while the trailer plan is unchanged. Without them the brief has
the schematic drawing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from delivery.models import LoadingBriefSend, LoadingBriefSettings
from django.conf import settings
from django.db.models import Max
from django.utils import timezone
from inventory.models import NotificationDelivery, TruckLoad
from notifications.compose import (
    ComposeError,
    enabled_templates,
    groups_for,
    render_message,
    rule_key,
    send_group,
)
from notifications.events import Attachment

logger = logging.getLogger(__name__)

LOADING_BRIEF = "loading_brief"
BRIEF_PART = "loading_brief"
PICTURES = ("guide", "side", "top")
Status = NotificationDelivery.Status
MAYBE_SENT = (Status.SENT, Status.SENDING, Status.UNCERTAIN)


def load_label(load):
    return f"Load {load.year}-{load.load_number}"


def plan_state(load):
    """(visualization, key). The key changes when the drawn trailer plan changes."""
    from delivery.services.load_pictures import load_drawing
    from delivery.views import _build_review_plan

    *_, visualization = _build_review_plan(load)
    return visualization, load_drawing(load, visualization)["key"]


def _folder(load) -> Path:
    return Path(settings.ORDER_PACKET_DIR) / "pictures" / str(load.pk)


def save_pictures(load, key, pictures):
    """Keep the newest set only."""
    folder = _folder(load)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in PICTURES:
        path = folder / f"{key}-{name}.jpg"
        # Written whole, then renamed, so a reader never sees half a picture.
        partial = path.with_suffix(".part")
        partial.write_bytes(pictures[name])
        partial.replace(path)
    for old in folder.iterdir():
        if not old.name.startswith(f"{key}-"):
            old.unlink(missing_ok=True)


def saved_pictures(load, key) -> dict | None:
    try:
        return {
            name: (_folder(load) / f"{key}-{name}.jpg").read_bytes()
            for name in PICTURES
        }
    except OSError:
        return None


def brief_filename(load):
    return f"{load_label(load)} Loading Brief.pdf"


def brief_attachment(load) -> Attachment:
    from delivery.services.load_summary import load_footprint
    from delivery.services.loading_guide import build_loading_guide
    from delivery.views import _dashboard_delivery_dates

    visualization, key = plan_state(load)
    width, length = load_footprint(load)
    pdf = build_loading_guide(
        load,
        visualization,
        width,
        length,
        load.received_date or _dashboard_delivery_dates().get(load.pk),
        pictures=saved_pictures(load, key),
    )
    return Attachment(brief_filename(load), pdf.getvalue(), "application/pdf")


def record_brief(load, group, result, key, *, automatic=False):
    """Remember who has which plan. An unknown outcome counts, so nobody gets two."""
    if result.status in MAYBE_SENT and group.has_part(BRIEF_PART):
        LoadingBriefSend.objects.create(
            load=load, emails=result.targets, plan_key=key, automatic=automatic
        )


def driver_person(load):
    return getattr(load.driver, "person", None) if load.driver_id else None


def brief_status(load, key=None):
    """("none" | "current" | "changed") for the load's driver."""
    person = driver_person(load)
    if person is None or not person.email:
        return "none"
    for sent in load.brief_sends.all():  # newest first
        if person.email.lower() in {email.lower() for email in sent.emails}:
            key = key or plan_state(load)[1]
            return "current" if sent.plan_key == key else "changed"
    return "none"


def due_date(pickup, days_before):
    """A due day on a weekend moves back to Friday, when someone is there to see it."""
    due = pickup - timedelta(days=days_before)
    return due - timedelta(days=max(0, due.weekday() - 4))


@dataclass(frozen=True)
class DueBrief:
    load: TruckLoad
    state: str  # "none" or "changed"
    problem: str = ""

    @property
    def message(self):
        label = load_label(self.load)
        pickup = f"{self.load.pickup_date:%a, %b %d}"
        if self.problem:
            return f"{label} picks up {pickup}. {self.problem}"
        driver = self.load.driver.display_name
        if self.state == "changed":
            return (
                f"{label} picks up {pickup}. The trailer plan changed after {driver} "
                "got the Loading Brief."
            )
        return f"{label} picks up {pickup}. Send the Loading Brief to {driver}."


def due_briefs(today=None) -> list[DueBrief]:
    """Ordered loads picking up soon whose driver does not have the current brief."""
    today = today or timezone.localdate()
    days = LoadingBriefSettings.current().days_before
    loads = (
        TruckLoad.objects.filter(
            ordered=True,
            received_date__isnull=True,
            pickup_date__gte=today,
            pickup_date__lte=today + timedelta(days=days + 2),
        )
        .select_related("driver__person")
        .prefetch_related("brief_sends")
        .order_by("pickup_date", "load_number")
    )
    found = []
    for load in loads:
        if due_date(load.pickup_date, days) > today:
            continue
        person = driver_person(load)
        if not load.driver_id:
            found.append(DueBrief(load, "none", "It has no driver yet."))
        elif person is None or not person.email or not person.active:
            name = load.driver.display_name
            found.append(DueBrief(load, "none", f"{name} has no working email yet."))
        elif (state := brief_status(load)) != "current":
            found.append(DueBrief(load, state))
    return found


def brief_history(load):
    return NotificationDelivery.objects.filter(
        event_type=LOADING_BRIEF, event_key__startswith=f"loading_brief:{load.pk}:"
    ).select_related("actor")


def latest_brief_id(load):
    return brief_history(load).aggregate(last=Max("pk"))["last"] or 0


def send_brief(load, *, actor, after, skip=(), one_offs=(), automatic=False):
    """Send every Loading Brief email that is turned on.

    ``after`` is the newest delivery the sender saw. Two tabs or a double click share
    it, so together they send once.
    """
    data = {"load": load}
    groups = [
        group
        for template in enabled_templates(LOADING_BRIEF)
        for group in groups_for(template, data, skip=skip, one_offs=one_offs)
    ]
    if not groups:
        raise ComposeError("There is no one to send this to.")
    driver = driver_person(load)
    if automatic and not any(
        group.has_part(BRIEF_PART) and driver and driver.email in group.emails
        for group in groups
    ):
        raise ComposeError("The Loading Brief PDF does not reach the driver.")
    key, cache = plan_state(load)[1], {}
    # Everything is made before anything is sent.
    messages = [
        render_message(group.template, group.sections, data, cache=cache)
        for group in groups
    ]
    results = []
    for group, message in zip(groups, messages):
        result = send_group(
            group,
            message,
            event_type=LOADING_BRIEF,
            event_key=f"loading_brief:{load.pk}:{after}",
            slug=rule_key("loading-brief", group),
            actor=actor,
            audit={"load_id": load.pk, "automatic": automatic},
        )
        if not result.duplicate:
            record_brief(load, group, result, key, automatic=automatic)
        results.append(result)
    return results
