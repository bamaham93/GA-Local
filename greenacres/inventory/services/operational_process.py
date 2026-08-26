from __future__ import annotations

from datetime import date

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from inventory.models import Shed, TruckLoad


def build_operational_process_stages(request, *, today: date | None = None) -> list[dict]:
    """Return the CrossCut lifecycle strip stages for the current request."""
    today = today or timezone.localdate()
    current_stage = _current_stage_key(request)

    shed_counts = Shed.objects.aggregate(
        wishlist=Count("id", filter=Q(status=Shed.Status.WISH_LIST)),
        to_order=Count("id", filter=Q(status=Shed.Status.TO_ORDER)),
        ordered=Count("id", filter=Q(status=Shed.Status.ORDERED)),
        inventory=Count("id", filter=Q(status=Shed.Status.INVENTORY)),
        sold=Count("id", filter=Q(status=Shed.Status.SOLD)),
        wishlist_reviews=Count(
            "id",
            filter=Q(status=Shed.Status.WISH_LIST)
            & (Q(reviewed_by_1__isnull=True) | Q(reviewed_by_2__isnull=True)),
        ),
        to_order_reviews=Count(
            "id",
            filter=Q(status=Shed.Status.TO_ORDER)
            & (Q(reviewed_by_1__isnull=True) | Q(reviewed_by_2__isnull=True)),
        ),
        ordered_reviews=Count(
            "id",
            filter=Q(status=Shed.Status.ORDERED)
            & (Q(reviewed_by_1__isnull=True) | Q(reviewed_by_2__isnull=True)),
        ),
        inventory_reviews=Count(
            "id",
            filter=Q(status=Shed.Status.INVENTORY)
            & (Q(reviewed_by_1__isnull=True) | Q(reviewed_by_2__isnull=True)),
        ),
        sold_reviews=Count(
            "id",
            filter=Q(status=Shed.Status.SOLD)
            & (Q(reviewed_by_1__isnull=True) | Q(reviewed_by_2__isnull=True)),
        ),
        unassigned_pipeline=Count(
            "id",
            filter=Q(
                status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED],
                load__isnull=True,
            ),
        ),
    )

    load_counts = TruckLoad.objects.aggregate(
        scheduled=Count(
            "id",
            filter=Q(pickup_date__isnull=False, received_date__isnull=True),
        ),
        overdue=Count(
            "id",
            filter=Q(pickup_date__lt=today, received_date__isnull=True),
        ),
        no_date=Count("id", filter=Q(pickup_date__isnull=True)),
    )

    scheduled_loads = load_counts["scheduled"]
    overdue_loads = load_counts["overdue"]
    no_date_loads = load_counts["no_date"]
    unassigned_pipeline_sheds = shed_counts["unassigned_pipeline"]
    planning_exceptions = no_date_loads + unassigned_pipeline_sheds
    review_counts = {
        Shed.Status.WISH_LIST: shed_counts["wishlist_reviews"],
        Shed.Status.TO_ORDER: shed_counts["to_order_reviews"],
        Shed.Status.ORDERED: shed_counts["ordered_reviews"],
        Shed.Status.INVENTORY: shed_counts["inventory_reviews"],
        Shed.Status.SOLD: shed_counts["sold_reviews"],
    }

    return [
        _stage(
            "wishlist",
            "Wishlist",
            reverse("wishlist") + "#wishlist-stage",
            shed_counts["wishlist"],
            _review_health(review_counts[Shed.Status.WISH_LIST]),
            _stage_detail(
                f"{_count_label(shed_counts['wishlist'], 'shed')} in Wish List",
                review_counts[Shed.Status.WISH_LIST],
            ),
            "Open Wish List",
            current_stage,
            "wishlist",
            "brand",
            exception_count=review_counts[Shed.Status.WISH_LIST],
        ),
        _stage(
            "to_order",
            "To Order",
            reverse("wishlist") + "#to-order-stage",
            shed_counts["to_order"],
            _review_health(review_counts[Shed.Status.TO_ORDER]),
            _stage_detail(
                f"{_count_label(shed_counts['to_order'], 'shed')} ready to order",
                review_counts[Shed.Status.TO_ORDER],
            ),
            "Open To Order",
            current_stage,
            "to-order",
            "secondary",
            exception_count=review_counts[Shed.Status.TO_ORDER],
        ),
        _stage(
            "ordered",
            "Ordered",
            reverse("wishlist") + "#ordered-stage",
            shed_counts["ordered"],
            _review_health(review_counts[Shed.Status.ORDERED]),
            _stage_detail(
                f"{_count_label(shed_counts['ordered'], 'shed')} ordered",
                review_counts[Shed.Status.ORDERED],
            ),
            "Open Ordered",
            current_stage,
            "ordered",
            "brand",
            exception_count=review_counts[Shed.Status.ORDERED],
        ),
        _stage(
            "loads",
            "Loads",
            reverse("loads"),
            scheduled_loads,
            "attention" if overdue_loads else "normal",
            _loads_detail(scheduled_loads, overdue_loads),
            "Review Loads",
            current_stage,
            "incoming-load",
            "workflow",
            exception_count=overdue_loads,
        ),
        _stage(
            "load_planning",
            "Load Planning",
            reverse("load_planning_dashboard"),
            planning_exceptions,
            "blocking" if planning_exceptions else "normal",
            _planning_detail(no_date_loads, unassigned_pipeline_sheds),
            "Open Load Planning",
            current_stage,
            "load-planning",
            "brand",
            exception_count=planning_exceptions,
        ),
        _stage(
            "inventory",
            "Inventory",
            reverse("home"),
            shed_counts["inventory"],
            _review_health(review_counts[Shed.Status.INVENTORY]),
            _stage_detail(
                f"{_count_label(shed_counts['inventory'], 'shed')} in inventory",
                review_counts[Shed.Status.INVENTORY],
            ),
            "Open Inventory",
            current_stage,
            "inventory",
            "workflow",
            exception_count=review_counts[Shed.Status.INVENTORY],
        ),
        _stage(
            "sold",
            "Sold",
            reverse("sold_sheds"),
            shed_counts["sold"],
            _review_health(review_counts[Shed.Status.SOLD]),
            _stage_detail(
                f"{_count_label(shed_counts['sold'], 'shed')} sold",
                review_counts[Shed.Status.SOLD],
            ),
            "Open Sold Sheds",
            current_stage,
            "sold",
            "workflow",
            exception_count=review_counts[Shed.Status.SOLD],
        ),
    ]


def _stage(
    key: str,
    label: str,
    url: str,
    count: int,
    health: str,
    detail: str,
    action_label: str,
    current_stage: str | None,
    icon_name: str,
    icon_tone: str,
    *,
    exception_count: int = 0,
) -> dict:
    return {
        "key": key,
        "label": label,
        "url": url,
        "count": count,
        "exception_count": exception_count,
        "health": health,
        "detail": detail,
        "action_label": action_label,
        "is_current": key == current_stage,
        "icon_name": icon_name,
        "icon_tone": icon_tone,
    }


def _current_stage_key(request) -> str | None:
    resolver_match = getattr(request, "resolver_match", None)
    url_name = getattr(resolver_match, "url_name", "")
    if url_name == "wishlist":
        return "wishlist"
    if url_name == "loads":
        return "loads"
    if url_name == "load_planning_dashboard":
        return "load_planning"
    if url_name == "home":
        return "inventory"
    if url_name == "sold_sheds":
        return "sold"
    if url_name == "inventory_explorer" and request.GET.get("scope") == "sold":
        return "sold"
    return None


def _loads_detail(scheduled_loads: int, overdue_loads: int) -> str:
    if overdue_loads:
        return (
            f"{_count_label(overdue_loads, 'overdue load')} of "
            f"{_count_label(scheduled_loads, 'scheduled load')}"
        )
    return f"{_count_label(scheduled_loads, 'scheduled load')}"


def _planning_detail(no_date_loads: int, unassigned_sheds: int) -> str:
    if not no_date_loads and not unassigned_sheds:
        return "No obvious planning blocks"

    parts = []
    if no_date_loads:
        parts.append(f"{_count_label(no_date_loads, 'load')} missing pickup date")
    if unassigned_sheds:
        parts.append(f"{_count_label(unassigned_sheds, 'shed')} not assigned to a load")
    return "; ".join(parts)


def _review_health(open_review_count: int) -> str:
    if open_review_count:
        return "attention"
    return "normal"


def _stage_detail(base_detail: str, open_review_count: int) -> str:
    if not open_review_count:
        return base_detail
    return f"{base_detail}; {_count_label(open_review_count, 'review task')}"


def _count_label(count: int, singular: str) -> str:
    if count == 1:
        return f"1 {singular}"
    return f"{count} {singular}s"
