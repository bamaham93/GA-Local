"""Deployed-data check before retiring the legacy Floorplan Editor (#616).

Read-only. Run on each deployment (dev, then production):

    python -m greenacres.manage check_floorplan_retirement

It reports what the 3D Designer shows for the floorplan data that exists, so
staff can compare before switching FLOORPLAN_LEGACY_EDITOR off for good and
removing the legacy route. Exit status is 1 when a placement would be shown
as unplaced or unreadable in the Designer (review those sheds first).
"""

from collections import Counter

from django.core.management.base import BaseCommand
from inventory.designer_import import (
    OPENING_ALIASES,
    _normalized_name,
    convert_placement,
)
from inventory.designer_layout import can_open_in_designer, from_legacy
from inventory.models import FloorplanPlacement, ShedOption


class Command(BaseCommand):
    help = "Report how existing floorplan placements appear in the 3D Designer."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit", type=int, default=20, help="Sheds listed per problem."
        )

    def handle(self, *args, limit=20, **options):
        out = self.stdout
        locatable = ShedOption.objects.filter(is_locatable=True).order_by("name")
        modeled = [o for o in locatable if _normalized_name(o.name) in OPENING_ALIASES]
        listed = [o for o in locatable if o not in modeled]
        out.write(f"Locatable options: {locatable.count()}")
        out.write(f"  Drawn in 3D: {', '.join(o.name for o in modeled) or 'none'}")
        out.write(
            "  Floorplan items list (no 3D model): "
            f"{', '.join(o.name for o in listed) or 'none'}"
        )

        placements = FloorplanPlacement.objects.select_related(
            "shed", "option_assignment__option"
        )
        counts = Counter()
        problems = {"unplaced": [], "unreadable": [], "no_3d": [], "over": []}
        for p in placements.iterator():
            shed, option = p.shed, p.option_assignment.option
            counts["total"] += 1
            if p.wall == "interior" or not p.wall:
                counts["interior"] += 1
            if p.placement_index > p.option_assignment.quantity:
                problems["over"].append(p)
            try:
                width, length = int(shed.width), int(shed.length)
            except (TypeError, ValueError):
                problems["no_3d"].append(p)
                continue
            if _normalized_name(option.name) in OPENING_ALIASES:
                counts["3d"] += 1
                if convert_placement(p, width, length) is None:
                    problems["unplaced"].append(p)
            else:
                counts["listed"] += 1
                if from_legacy(p, width, length) is None:
                    problems["unreadable"].append(p)
        sheds_with = placements.values("shed").distinct().count()
        out.write(
            f"Placements: {counts['total']} on {sheds_with} sheds "
            f"({counts['3d']} drawn in 3D, {counts['listed']} in the items list, "
            f"{counts['interior']} interior)"
        )

        def report(key, heading):
            rows = problems[key]
            out.write(f"{heading}: {len(rows)}")
            for p in rows[:limit]:
                out.write(
                    f"  {p.shed.serial or p.shed.pk} · {p.option_assignment.option.name} "
                    f"#{p.placement_index} · {p.wall or 'interior'} "
                    f"({p.pos_x:.2f}, {p.pos_y:.2f})"
                )

        report("unplaced", "Door/window placements the Designer will ask to re-place")
        report(
            "unreadable", "Item placements the items list cannot show (kept as saved)"
        )
        report("over", "Placements beyond the option quantity (dropped on next save)")

        sheds = {p.shed_id: p.shed for p in placements}
        closed = [
            sheds[pk] for pk in sorted(sheds) if not can_open_in_designer(sheds[pk])
        ]
        out.write(
            f"Sheds with placements that cannot open in 3D (legacy editor fallback): {len(closed)}"
        )
        for shed in closed[:limit]:
            out.write(
                f"  {shed.serial or shed.pk} · {shed.get_style_display()} {shed.width}x{shed.length}"
            )

        from notifications.models import Notification

        open_reminders = Notification.objects.filter(
            dismissed=False, category__startswith="floorplan_unplaced_"
        ).count()
        out.write(f"Open unplaced-item reminders: {open_reminders}")

        if problems["unplaced"] or problems["unreadable"]:
            out.write(
                self.style.WARNING(
                    "Review the sheds above before retiring the legacy editor."
                )
            )
            raise SystemExit(1)
        out.write(self.style.SUCCESS("No placement needs review."))
