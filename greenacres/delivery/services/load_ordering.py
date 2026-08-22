from dataclasses import dataclass
from datetime import date

from django.db.models import Q
from django.utils import timezone
from inventory.models import Shed, ShadeStructure, TruckLoad


@dataclass(frozen=True)
class LoadOrderingResult:
    order_date: date
    sheds_marked_ordered: int
    shade_structures_dated: int


def mark_load_ordered(
    load: TruckLoad, *, ordered_date: date | None = None, user=None
) -> LoadOrderingResult:
    ordered_date = ordered_date or timezone.localdate()

    load.ordered = True
    load.order_date = ordered_date
    load.save(update_fields=["ordered", "order_date"])

    shed_scope = Q(load=load) | Q(contained_in_shed__load=load)
    Shed.objects.filter(shed_scope, order_date__isnull=True).update(
        order_date=ordered_date
    )
    shade_scope = Q(load=load) | Q(contained_in_shed__load=load)
    ShadeStructure.objects.filter(shade_scope, order_date__isnull=True).update(
        order_date=ordered_date
    )

    to_order_sheds = list(Shed.objects.filter(shed_scope, status=Shed.Status.TO_ORDER))
    for shed in to_order_sheds:
        shed.status = Shed.Status.ORDERED
        if user is not None and getattr(user, "is_authenticated", False):
            shed._status_changed_by = user
        shed.save(update_fields=["status"])

    shade_structures_dated = ShadeStructure.objects.filter(
        shade_scope, order_date=ordered_date
    ).count()

    return LoadOrderingResult(
        order_date=ordered_date,
        sheds_marked_ordered=len(to_order_sheds),
        shade_structures_dated=shade_structures_dated,
    )
