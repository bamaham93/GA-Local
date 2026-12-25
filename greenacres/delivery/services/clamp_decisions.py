"""Clamp choices, what they were based on, and when they need another look (#684).

The browser works out each suggestion from the real roof shapes
(``static/delivery/clamp_rules.js``). This module holds the policy settings, records
what the planner chose, and fingerprints the facts behind a suggestion so that a
changed load is noticed. It never changes a clamp choice.
"""

import hashlib
import json

from delivery.models import ClampDecision
from inventory.models import FloorplanPlacement

# docs/shed-loading-policy.md. While the policy is a draft, nothing is ever suggested
# as "not required": a roof that looks sheltered still goes to review.
POLICY = {"version": "draft-2026-12.2", "approved": False}


def _facts(box, sheds, placements):
    """Everything about one item that can change a clamp suggestion."""
    shed = sheds.get(box["id"]) if box["kind"] == "shed" else None
    if shed is None:
        return [box["kind"], box["id"]]
    return [
        "shed",
        shed.pk,
        shed.style,
        shed.width,
        shed.length,
        bool(shed.NED),
        bool(box["is_kit"]),
        shed.roofing_color,
        shed.door_location,
        # Wall raises, dormers and roof options change the shape.
        sorted((link.option_id, link.quantity) for link in shed.option_links.all()),
        sorted(placements.get(shed.pk, [])),
        box["shed_height_inches"],
        box["has_height_override"],
    ]


def add_clamp_state(load, visualization, sheds):
    """Add each shed's fingerprint, last decision and whether it is out of date."""
    sheds = {shed.pk: shed for shed in sheds}
    if not sheds:
        return
    placements = {}
    for pk, *spot in FloorplanPlacement.objects.filter(shed_id__in=sheds).values_list(
        "shed_id", "option_assignment_id", "placement_index", "wall", "pos_x", "pos_y"
    ):
        placements.setdefault(pk, []).append([str(value) for value in spot])
    history = {}
    for decision in ClampDecision.objects.filter(load=load).select_related(
        "created_by"
    ):
        history.setdefault(decision.shed_id, []).append(decision)

    ahead = None
    for deck in visualization["decks"]:
        for box in deck["boxes"]:
            here = [_facts(box, sheds, placements), deck["name"], deck["height_inches"]]
            if shed := sheds.get(box["id"]) if box["kind"] == "shed" else None:
                content = json.dumps([POLICY, here, ahead], sort_keys=True, default=str)
                key = hashlib.sha256(content.encode()).hexdigest()
                decisions = history.get(shed.pk, [])
                last = decisions[0] if decisions else None
                chosen = (
                    ("yes" if box["clamps_required"] else "no")
                    if box["clamps_reviewed"]
                    else "unset"
                )
                box["clamp_conditions"] = key
                box["clamps_stale"] = bool(
                    last
                    and chosen != "unset"
                    and last.choice == chosen
                    and last.conditions != key
                )
                position = getattr(shed, "planner_position", None)
                if position is not None:
                    position["conditions"] = key
                    position["stale"] = box["clamps_stale"]
                    position["decisions"] = decisions[:5]
            ahead = here


def record_decision(load, shed, choice, user, posted, conditions):
    """Keep every choice, with the suggestion that was on screen at the time."""
    return ClampDecision.objects.create(
        load=load,
        shed=shed,
        choice=choice,
        suggestion=posted.get("suggestion", ""),
        suggestion_reason=posted.get("suggestion_reason", "")[:400],
        note=posted.get("note", "").strip()[:300],
        policy_version=POLICY["version"],
        conditions=conditions,
        created_by=user if user.is_authenticated else None,
    )
