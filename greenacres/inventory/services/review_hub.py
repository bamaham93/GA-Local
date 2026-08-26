from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Count, Q, QuerySet
from django.urls import reverse

from inventory.models import Shed


REVIEW_FILTER_ALL = "all"
REVIEW_FILTER_NEEDS_MANAGER = "needs_manager"
REVIEW_FILTER_NEEDS_SALES = "needs_sales"
REVIEW_FILTER_APPROVED = "approved"

REVIEW_FILTERS = {
    REVIEW_FILTER_ALL,
    REVIEW_FILTER_NEEDS_MANAGER,
    REVIEW_FILTER_NEEDS_SALES,
    REVIEW_FILTER_APPROVED,
}


@dataclass(frozen=True)
class LifecycleStage:
    key: str
    label: str
    status: str
    url_name: str
    anchor: str


LIFECYCLE_STAGES = (
    LifecycleStage(
        "wishlist", "Wishlist", Shed.Status.WISH_LIST, "wishlist", "wishlist-stage"
    ),
    LifecycleStage(
        "to_order", "To Order", Shed.Status.TO_ORDER, "wishlist", "to-order-stage"
    ),
    LifecycleStage(
        "ordered", "Ordered", Shed.Status.ORDERED, "wishlist", "ordered-stage"
    ),
    LifecycleStage("inventory", "Inventory", Shed.Status.INVENTORY, "home", ""),
    LifecycleStage("sold", "Sold", Shed.Status.SOLD, "sold_sheds", ""),
)


def normalize_review_filter(value: str | None) -> str:
    value = (value or REVIEW_FILTER_ALL).strip().lower()
    if value not in REVIEW_FILTERS:
        return REVIEW_FILTER_ALL
    return value


def filter_sheds_by_review(qs: QuerySet, review_filter: str) -> QuerySet:
    review_filter = normalize_review_filter(review_filter)
    if review_filter == REVIEW_FILTER_NEEDS_MANAGER:
        return qs.filter(reviewed_by_1__isnull=True)
    if review_filter == REVIEW_FILTER_NEEDS_SALES:
        return qs.filter(reviewed_by_1__isnull=False, reviewed_by_2__isnull=True)
    if review_filter == REVIEW_FILTER_APPROVED:
        return qs.filter(reviewed_by_1__isnull=False, reviewed_by_2__isnull=False)
    return qs


def annotate_review_task_status(sheds) -> list[Shed]:
    sheds = list(sheds)
    for shed in sheds:
        if not shed.reviewed_by_1_id:
            shed.review_task_status_key = REVIEW_FILTER_NEEDS_MANAGER
            shed.review_task_status_label = "Needs Manager Review"
            shed.review_task_status_class = "text-bg-warning"
            shed.review_task_detail = "No review recorded"
            shed.review_task_is_open = True
        elif not shed.reviewed_by_2_id:
            shed.review_task_status_key = REVIEW_FILTER_NEEDS_SALES
            shed.review_task_status_label = "Needs Sales Review"
            shed.review_task_status_class = "text-bg-info"
            shed.review_task_detail = _reviewer_detail("First review", shed)
            shed.review_task_is_open = True
        else:
            shed.review_task_status_key = REVIEW_FILTER_APPROVED
            shed.review_task_status_label = "Approved"
            shed.review_task_status_class = "text-bg-success"
            shed.review_task_detail = "Two reviews complete"
            shed.review_task_is_open = False
    return sheds


def build_review_task_hub(active_filter: str = REVIEW_FILTER_ALL) -> dict:
    active_filter = normalize_review_filter(active_filter)
    stage_rows = []
    totals = {
        "total": 0,
        "open": 0,
        REVIEW_FILTER_NEEDS_MANAGER: 0,
        REVIEW_FILTER_NEEDS_SALES: 0,
        REVIEW_FILTER_APPROVED: 0,
    }

    for stage in LIFECYCLE_STAGES:
        counts = _review_counts_for_status(stage.status)
        for key, value in counts.items():
            totals[key] += value
        stage_rows.append(
            {
                "key": stage.key,
                "label": stage.label,
                "url": _stage_url(stage),
                "total": counts["total"],
                "open": counts["open"],
                "needs_manager": counts[REVIEW_FILTER_NEEDS_MANAGER],
                "needs_sales": counts[REVIEW_FILTER_NEEDS_SALES],
                "approved": counts[REVIEW_FILTER_APPROVED],
            }
        )

    return {
        "active_filter": active_filter,
        "filter_options": _filter_options(totals, active_filter),
        "stages": stage_rows,
        "totals": totals,
    }


def _review_counts_for_status(status: str) -> dict[str, int]:
    counts = Shed.objects.filter(status=status).aggregate(
        total=Count("id"),
        needs_manager=Count("id", filter=Q(reviewed_by_1__isnull=True)),
        needs_sales=Count(
            "id", filter=Q(reviewed_by_1__isnull=False, reviewed_by_2__isnull=True)
        ),
        approved=Count(
            "id", filter=Q(reviewed_by_1__isnull=False, reviewed_by_2__isnull=False)
        ),
    )
    counts["open"] = counts["needs_manager"] + counts["needs_sales"]
    return counts


def _filter_options(totals: dict[str, int], active_filter: str) -> list[dict]:
    options = [
        (REVIEW_FILTER_ALL, "All Review Tasks", totals["total"]),
        (
            REVIEW_FILTER_NEEDS_MANAGER,
            "Needs Manager Review",
            totals[REVIEW_FILTER_NEEDS_MANAGER],
        ),
        (
            REVIEW_FILTER_NEEDS_SALES,
            "Needs Sales Review",
            totals[REVIEW_FILTER_NEEDS_SALES],
        ),
        (REVIEW_FILTER_APPROVED, "Approved", totals[REVIEW_FILTER_APPROVED]),
    ]
    return [
        {
            "key": key,
            "label": label,
            "count": count,
            "is_active": key == active_filter,
            "query": f"?review={key}",
        }
        for key, label, count in options
    ]


def _stage_url(stage: LifecycleStage) -> str:
    url = reverse(stage.url_name)
    if stage.anchor:
        return f"{url}#{stage.anchor}"
    return url


def _reviewer_detail(prefix: str, shed: Shed) -> str:
    reviewer = shed.reviewed_by_1
    if not reviewer:
        return prefix
    reviewer_label = reviewer.get_full_name() or reviewer.get_username()
    return f"{prefix}: {reviewer_label}"
