"""Compare shared shed geometry with the load planner's figures. Changes nothing."""

import csv

from delivery.constraints import NED_EAVES_INCHES
from delivery.services.load_planner import _build_base_height_map
from delivery.services.shed_heights import get_height_settings
from delivery.validators import get_shed_planning_height
from django.core.management.base import BaseCommand
from inventory.models import Shed
from inventory.shed_geometry import MEASURED, geometry_for_shed

COLUMNS = (
    "serial",
    "style",
    "size",
    "planner_height_in",
    "geometry_height_in",
    "difference_in",
    "geometry_basis",
    "planner_eave_per_end_in",
    "geometry_eave_per_end_in",
    "missing",
)


def comparison_row(shed, *, height_settings=None, base_heights=None):
    geometry = geometry_for_shed(shed)
    planner = (
        float(
            get_shed_planning_height(
                shed, height_settings=height_settings, base_heights=base_heights
            )
        )
        * 12
    )
    height = geometry.bounds.get("height")
    drawn = height.value * 12 if height and height.value else None
    overhang = geometry.roof["overhang"] if geometry.roof else None
    return {
        "serial": shed.serial,
        "style": shed.get_style_display(),
        "size": f"{shed.width}x{shed.length}",
        "planner_height_in": round(planner, 1),
        "geometry_height_in": round(drawn, 1) if drawn else "",
        "difference_in": round(drawn - planner, 1) if drawn else "",
        "geometry_basis": height.basis if height else "unknown",
        "planner_eave_per_end_in": NED_EAVES_INCHES if shed.NED else 0,
        "geometry_eave_per_end_in": (
            round(overhang["right"] * 12, 1) if overhang else ""
        ),
        "missing": "; ".join(geometry.missing),
    }


class Command(BaseCommand):
    help = "List shed heights and eaves from the shared geometry beside the load planner's."

    def add_arguments(self, parser):
        parser.add_argument(
            "--status",
            nargs="*",
            default=[Shed.Status.TO_ORDER, Shed.Status.ORDERED, Shed.Status.INVENTORY],
            choices=Shed.Status.values,
        )
        parser.add_argument(
            "--over",
            type=float,
            default=0,
            help="Show only heights that differ by at least this many inches.",
        )

    def handle(self, *args, **options):
        height_settings, base_heights = get_height_settings(), _build_base_height_map()
        writer = csv.DictWriter(self.stdout, COLUMNS, lineterminator="\n")
        writer.writeheader()
        checked = shown = measured = 0
        sheds = Shed.objects.filter(status__in=options["status"]).order_by("serial")
        for shed in sheds.prefetch_related("options"):
            checked += 1
            row = comparison_row(
                shed, height_settings=height_settings, base_heights=base_heights
            )
            measured += row["geometry_basis"] == MEASURED
            difference = row["difference_in"]
            if difference != "" and abs(difference) < options["over"]:
                continue
            shown += 1
            writer.writerow(row)
        self.stderr.write(
            f"{checked} sheds checked, {shown} listed, {measured} with an entered height."
        )
