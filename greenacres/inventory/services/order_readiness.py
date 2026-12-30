"""Is this shed, or this load, ready to order? (issue #686)

Checks only report. Someone can go ahead with an open one by noting why (OrderNote). They do not change a shed's stage and they do not stop the
existing ordering, printing or load actions.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from inventory.models import OrderNote, OrderVerification, Shed, ShedSheet
from inventory.notification_events import LOAD_ORDER
from inventory.services.order_documents import current_sheets
from inventory.services.order_spec import (
    PLACED,
    build_order_spec,
    color_name,
    is_stock,
    preview_exceptions,
    spec_fingerprint,
)
from notifications.compose import enabled_templates
from notifications.models import Person, PersonCategory

from greenacres.designer_colors import PART_FIELDS

READY, REVIEW, BLOCKED = "ready", "review", "blocked"
NOT_APPLICABLE = "na"
LABELS = {
    READY: "Ready",
    REVIEW: "Review required",
    BLOCKED: "Problem",
    NOT_APPLICABLE: "Not applicable",
}
BADGES = {
    READY: "text-bg-success",
    REVIEW: "text-bg-warning",
    BLOCKED: "text-bg-danger",
    NOT_APPLICABLE: "text-bg-light border",
}
_ORDER = {BLOCKED: 0, REVIEW: 1, READY: 2}


@dataclass(frozen=True)
class Check:
    key: str
    name: str
    state: str
    detail: str
    url: str = ""
    action: str = ""
    # What a note is about, for wording that is not the same for everyone, such as a
    # date in each person's time zone. Without it, a note is tied to the wording.
    context: str = ""
    note: object = None

    @property
    def label(self):
        return "Going ahead" if self.note else LABELS[self.state]

    @property
    def badge(self):
        return "text-bg-info" if self.note else BADGES[self.state]

    @property
    def open(self):
        return self.state in (REVIEW, BLOCKED) and not self.note


@dataclass
class Readiness:
    subject: object
    checks: list[Check]
    lines: list = None
    verification: object = None

    @property
    def state(self):
        states = [
            check.state
            for check in self.checks
            if check.state in _ORDER and not check.note
        ]
        return min(states, key=_ORDER.get, default=READY)

    @property
    def label(self):
        return LABELS[self.state]

    @property
    def badge(self):
        return BADGES[self.state]

    @property
    def open_checks(self):
        return [check for check in self.checks if check.open]


def _about(key, detail, context):
    return (key, context or detail)


def _context(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def with_notes(checks, **subject):
    """Attach the newest note that still describes each open problem."""
    notes = {}
    for note in OrderNote.objects.filter(
        withdrawn_at__isnull=True, **subject
    ).select_related("created_by", "gap"):
        notes.setdefault(_about(note.check_key, note.problem, note.context), note)
    return [
        (
            replace(
                check, note=notes.get(_about(check.key, check.detail, check.context))
            )
            if check.open
            else check
        )
        for check in checks
    ]


def _person(user):
    return (user.get_full_name() or user.username) if user else "a former user"


def buildsheet_check(shed, fingerprint):
    sheets = current_sheets(shed)
    url = reverse("shed_sheets", args=[shed.pk])
    if not sheets:
        return Check("buildsheet", "Buildsheet", READY, "CrossCut's own.", url)
    stale = [sheet for sheet in sheets if sheet.fingerprint != fingerprint]
    if stale:
        return Check(
            "buildsheet",
            "Buildsheet",
            REVIEW,
            f"The shed changed after {_person(stale[-1].uploaded_by)} uploaded a sheet "
            f"on {timezone.localtime(stale[-1].uploaded_at):%b %d, %Y}. Check that the sheet is still right.",
            url,
            "Open sheets",
            context=_context(fingerprint, [sheet.pk for sheet in stale]),
        )
    own = [sheet for sheet in sheets if sheet.kind == ShedSheet.Kind.REPLACE]
    extra = sum(sheet.pages for sheet in sheets if sheet.kind == ShedSheet.Kind.EXTRA)
    text = (
        f"Your own, uploaded by {_person(own[-1].uploaded_by)}"
        if own
        else "CrossCut's own"
    )
    if extra:
        text += f", plus {extra} extra page{'s' if extra > 1 else ''}"
    return Check("buildsheet", "Buildsheet", READY, text + ".", url)


def verification_check(shed, verification, fingerprint):
    url, stock = reverse("order_verification", args=[shed.pk]), is_stock(shed)
    name = "Stock specification reviewed" if stock else "Invoice verified"
    if not (shed.customer_code or "").strip():
        return Check(
            "verified",
            name,
            BLOCKED,
            "No customer ID. Enter the customer's ID, or GAGA for a stock shed.",
            reverse("edit_shed", args=[shed.pk]),
            "Edit shed",
        )
    wanted = "stock" if stock else "invoice"
    if verification is None or verification.basis != wanted:
        detail = (
            "Nobody has reviewed this stock specification yet."
            if stock
            else "Nobody has compared this shed with its invoice yet."
        )
        return Check("verified", name, REVIEW, detail, url, "Compare")
    who = verification.verified_by
    by = _person(who)
    when = f"{timezone.localtime(verification.verified_at):%b %d, %Y}"
    if verification.fingerprint != fingerprint:
        return Check(
            "verified",
            name,
            REVIEW,
            f"The shed changed after {by} checked it on {when}. Compare it again.",
            url,
            "Compare again",
        )
    if verification.result == OrderVerification.Result.DIFFERS:
        return Check(
            "verified",
            name,
            BLOCKED,
            f"{by} recorded differences on {when}. Correct them, then compare again.",
            url,
            "See differences",
        )
    reference = "" if stock else f" against invoice {verification.invoice_number}"
    return Check("verified", name, READY, f"Checked{reference} by {by}, {when}.", url)


def details_check(shed, lines):
    """Facts the manufacturer needs that are missing or contradict each other."""
    blocked, review = [], []
    for label, value in (
        ("siding color", shed.siding_color),
        ("trim color", shed.trim_color),
        ("roof color", shed.roofing_color),
    ):
        if not value:
            blocked.append(f"{label} is not set")
    custom = [
        label
        for label, name in (
            ("siding", "siding_color"),
            ("trim", "trim_color"),
            ("window trim", "window_trim_color"),
            ("shutter", "shutter_color"),
            ("door", "door_color"),
            ("roof", "roofing_color"),
        )
        if getattr(shed, name) == "custom"
        and not (
            getattr(shed, name.removesuffix("_color") + "_custom_paint_code", "")
            or getattr(shed, name.removesuffix("_color") + "_custom_paint_name", "")
        )
    ]
    if custom:
        target = review if (shed.notes or "").strip() else blocked
        target.append(
            f"custom {', '.join(custom)} color: "
            + ("check that the notes name it" if shed.notes else "name it in the notes")
        )
    if not shed.door_location:
        review.append("door location is not set")
    uncoded = [
        line.title
        for line in lines
        if line.key.startswith("option") and not line.item_id
    ]
    if uncoded:
        review.append(f"no EBMS code for {', '.join(uncoded)}")
    for item in preview_exceptions(shed):
        name = item["field"]
        if name in PART_FIELDS.values() and item["value"] != "custom":
            if getattr(shed, name) != "custom":
                review.append(
                    f"{color_name(shed, name)} is not offered as a "
                    f"{name.removesuffix('_color').replace('_', ' ')} color "
                    "for this material in the Designer"
                )
        elif name == "style":
            review.append("this style is not in the Designer")
    problems = blocked + review
    state = BLOCKED if blocked else REVIEW if review else READY
    detail = "; ".join(problems)
    return Check(
        "details",
        "Construction details",
        state,
        (detail[:1].upper() + detail[1:] + ".") if detail else "Nothing missing.",
        reverse("edit_shed", args=[shed.pk]) if problems else "",
        "Edit shed",
    )


def placement_check(shed, lines):
    needed = [line for line in lines if line.placement == PLACED]
    url = reverse("designer_open", args=[shed.pk])
    if not needed:
        return Check(
            "placed", "Features placed", NOT_APPLICABLE, "Nothing needs a position."
        )
    missing = [line for line in needed if line.missing]
    if missing:
        text = ", ".join(
            f"{line.title} ({line.missing} of {line.required})" for line in missing
        )
        return Check(
            "placed",
            "Features placed",
            BLOCKED,
            f"Not placed: {text}.",
            url,
            "Place in Designer",
        )
    total = sum(line.required for line in needed)
    return Check("placed", "Features placed", READY, f"All {total} placed.", url)


def approval_check(shed):
    url = reverse("edit_shed", args=[shed.pk])
    if shed.reviewed_by_1_id and shed.reviewed_by_2_id:
        return Check("approved", "Staff approval", READY, "Both reviews are recorded.")
    detail = (
        "Needs a second review." if shed.reviewed_by_1_id else "Needs both reviews."
    )
    return Check("approved", "Staff approval", REVIEW, detail, url, "Open shed")


def shed_readiness(shed):
    lines, fingerprint = build_order_spec(shed), spec_fingerprint(shed)
    verification = shed.order_verifications.select_related("verified_by").first()
    checks = [
        # Going ahead without a comparison covers this specification only.
        replace(
            verification_check(shed, verification, fingerprint),
            context=_context(
                fingerprint,
                verification.pk if verification else None,
            ),
        ),
        details_check(shed, lines),
        placement_check(shed, lines),
        approval_check(shed),
        buildsheet_check(shed, fingerprint),
    ]
    return Readiness(
        shed, with_notes(checks, shed=shed), lines=lines, verification=verification
    )


def load_sheds(load):
    return (
        Shed.objects.filter(Q(load=load) | Q(contained_in_shed__load=load))
        .select_related("reviewed_by_1", "reviewed_by_2")
        .prefetch_related("options")
        .order_by("serial")
        .distinct()
    )


def load_readiness(load, visualization):
    """Checks for the load itself. Each shed keeps its own list."""
    from delivery.services.load_ordered_email import load_ordered_rule

    review = reverse("review_load", args=[load.pk])
    boxes = [box for deck in visualization["decks"] for box in deck["boxes"]]
    plan_state, plan = READY, []
    if visualization["unplaced"]:
        plan_state = BLOCKED
        plan.append("Not placed: " + ", ".join(visualization["unplaced"]) + ".")
    for alert in visualization["overhang_alerts"]:
        plan_state = BLOCKED
        plan.append(f"{alert['item_label']} extends past the trailer.")
    for alert in visualization["height_alerts"]:
        plan.append(f"{alert['item_label']}: {alert['message']}")
        # A caution covers most ordinary loads, so it is shown but does not hold one up.
        if alert["key"] != "caution" and plan_state != BLOCKED:
            plan_state = REVIEW
    if not boxes and not visualization["unplaced"]:
        plan_state, plan = BLOCKED, ["Nothing is assigned to this load."]

    undecided = [
        box["label"]
        for box in boxes
        if box["kind"] == "shed" and not box["clamps_reviewed"]
    ]
    recheck = [box["label"] for box in boxes if box.get("clamps_stale")]
    if built := enabled_templates(LOAD_ORDER):
        # The email builder sends everything at once, so ask about the shop.
        recipients = Person.objects.filter(
            active=True, categories__slug=PersonCategory.SHOP
        ).exclude(email="")
        recipients = recipients.exists()
        nobody = "No one in the Shop category has an email. Add them under Emails and People."
    else:
        rule = load_ordered_rule()
        recipients = bool(rule and rule.enabled and rule.recipients())
        nobody = "No one is on the load-ordered list. An administrator can add people."
    checks = [
        Check(
            "plan",
            "Trailer plan",
            plan_state,
            " ".join(plan) or "Everything is placed.",
            review,
            "Open load",
        ),
        Check(
            "clamps",
            "Roof clamps",
            REVIEW if undecided or recheck else READY if boxes else NOT_APPLICABLE,
            " ".join(
                [f"No decision yet for {', '.join(undecided)}."] * bool(undecided)
                + [f"Recheck {', '.join(recheck)}: the load changed."] * bool(recheck)
            )
            or "Every shed has a decision.",
            review,
            "Open load",
        ),
        Check(
            "pickup",
            "Pickup date",
            READY if load.pickup_date else REVIEW,
            f"{load.pickup_date:%b %d, %Y}" if load.pickup_date else "Not set.",
            "" if load.pickup_date else review,
            "Open load",
        ),
        Check(
            "recipients",
            "Order email recipients" if built else "Load email recipients",
            READY if recipients else REVIEW,
            "Set up." if recipients else nobody,
        ),
    ]
    return Readiness(load, with_notes(checks, load=load))
