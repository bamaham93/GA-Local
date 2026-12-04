"""
Search views for quick inventory lookup.
"""

from datetime import date

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import (
    ExtraLoadItem,
    HistoricalInventoryItem,
    ShadeStructure,
    Shed,
    TruckLoad,
)
from .selectors import annotate_sold_status_changed_at


def _load_query(query):
    normalized = (
        query.lower()
        .replace("truck", "")
        .replace("load", "")
        .replace("#", "")
        .replace("-", " ")
        .strip()
    )
    parts = [part for part in normalized.split() if part.isdigit()]
    q = (
        Q(load_number__icontains=query)
        | Q(year__icontains=query)
        | Q(notes__icontains=query)
    )
    if len(parts) == 1:
        q |= Q(load_number=int(parts[0])) | Q(year=int(parts[0]))
    elif len(parts) >= 2:
        q |= Q(year=int(parts[0]), load_number=int(parts[1]))
    return q


def _result(label, obj, title, details, url=None, actions=None, sort_date=None):
    return {
        "label": label,
        "object": obj,
        "title": title,
        "details": details,
        "url": url,
        "actions": actions or [],
        "sort_date": sort_date,
    }


def _buildsheet_action(shed):
    return {
        "label": "Buildsheet",
        "url": reverse("filled_form", args=[shed.id]),
        "target": "_blank",
        "rel": "noopener noreferrer",
    }


def _estimated_arrival_date(obj):
    pickup_date = getattr(obj, "pickup_date", None)
    if pickup_date:
        return pickup_date

    load = getattr(obj, "load", None)
    if load:
        return load.pickup_date
    return None


def _date_label(value):
    return value.strftime("%Y-%m-%d") if value else "TBD"


def _sold_status_changed_label(shed):
    if shed.status != Shed.Status.SOLD:
        return ""

    sold_at = getattr(shed, "sold_status_changed_at", None)
    if not sold_at:
        return " | Sold Date: Not recorded"
    return f" | Sold Date: {timezone.localtime(sold_at).date().isoformat()}"


def _customer_order_sort_key(result):
    sort_date = result["sort_date"]
    return (
        sort_date is None,
        sort_date or date.max,
        result["label"],
        result["title"],
    )


@login_required
def search_sheds(request):
    """
    Quick search for inventory, loads, shade structures, and historical records.
    - If a single shed is the only result: redirect to shed detail/edit page
    - If multiple result types match: show grouped results
    - If no results: show message with link to Inventory Explorer
    """
    query = request.GET.get("q", "").strip()

    if not query:
        return render(
            request,
            "inventory/search_results.html",
            {
                "title": "Search Sheds",
                "query": query,
                "results": [],
                "grouped_results": [],
                "count": 0,
                "show_empty": True,
            },
        )

    sheds = annotate_sold_status_changed_at(
        Shed.objects.filter(
            Q(serial__icontains=query)
            | Q(customer_code__icontains=query)
            | Q(width__icontains=query)
            | Q(length__icontains=query)
            | Q(style__icontains=query)
            | Q(notes__icontains=query)
            | Q(load__load_number__icontains=query)
            | Q(load__year__icontains=query)
        )
    ).select_related("load", "reviewed_by_1", "reviewed_by_2").prefetch_related(
        "options"
    )
    sheds = sheds.order_by("-status", "serial")

    loads = TruckLoad.objects.filter(_load_query(query)).order_by(
        "-year", "-load_number"
    )

    shade_structures = (
        ShadeStructure.objects.filter(
            Q(serial__icontains=query)
            | Q(customer_code__icontains=query)
            | Q(width__icontains=query)
            | Q(length__icontains=query)
            | Q(structure_style__icontains=query)
            | Q(shape__icontains=query)
            | Q(load__load_number__icontains=query)
            | Q(load__year__icontains=query)
        )
        .select_related("load", "contained_in_shed")
        .order_by("serial")
    )

    extra_items = (
        ExtraLoadItem.objects.filter(
            Q(name__icontains=query)
            | Q(serial__icontains=query)
            | Q(customer_code__icontains=query)
            | Q(category__icontains=query)
            | Q(notes__icontains=query)
            | Q(width__icontains=query)
            | Q(length__icontains=query)
            | Q(load__load_number__icontains=query)
            | Q(load__year__icontains=query)
        )
        .select_related("load")
        .order_by("name", "serial")
    )

    historical_items = HistoricalInventoryItem.objects.filter(
        Q(serial_number__icontains=query)
        | Q(customer_code__icontains=query)
        | Q(vendor_code__icontains=query)
        | Q(raw_description__icontains=query)
        | Q(status__icontains=query)
        | Q(product_category__icontains=query)
        | Q(material__icontains=query)
        | Q(source_name__icontains=query)
    ).order_by("serial_number")

    count = (
        sheds.count()
        + loads.count()
        + shade_structures.count()
        + extra_items.count()
        + historical_items.count()
    )

    customer_order_results = [
        _result(
            "Shed",
            shed,
            shed.serial or "Unserialed Shed",
            (
                f"Customer: {shed.customer_code or 'No customer'} | "
                f"ETA: {_date_label(_estimated_arrival_date(shed))} | "
                f"{shed.width}x{shed.length} | {shed.get_status_display()}"
                f"{_sold_status_changed_label(shed)}"
            ),
            reverse("edit_shed", args=[shed.id]),
            [
                {"label": "Edit", "url": reverse("edit_shed", args=[shed.id])},
                _buildsheet_action(shed),
            ],
            _estimated_arrival_date(shed),
        )
        for shed in sheds.filter(customer_code__icontains=query)
    ]
    customer_order_results.extend(
        [
            _result(
                "Shade Structure",
                structure,
                structure.serial or "Unserialed Shade Structure",
                (
                    f"Customer: {structure.customer_code or 'No customer'} | "
                    f"ETA: {_date_label(_estimated_arrival_date(structure))} | "
                    f"{structure.width}x{structure.length} | "
                    f"{structure.get_structure_style_display()}"
                ),
                reverse("edit_shade_structure", args=[structure.id]),
                sort_date=_estimated_arrival_date(structure),
            )
            for structure in shade_structures.filter(customer_code__icontains=query)
        ]
    )
    customer_order_results.extend(
        [
            _result(
                "Extra Item",
                item,
                f"{item.serial} - {item.name}" if item.serial else item.name,
                (
                    f"Customer: {item.customer_code or 'No customer'} | "
                    f"ETA: {_date_label(_estimated_arrival_date(item))} | "
                    f"{item.get_category_display()} | "
                    f"{item.width or '?'}x{item.length or '?'} | "
                    f"Load: {item.load or 'Unassigned'}"
                ),
                (
                    reverse("review_load", args=[item.load_id])
                    if item.load_id
                    else reverse("loads")
                ),
                sort_date=_estimated_arrival_date(item),
            )
            for item in extra_items.filter(customer_code__icontains=query)
        ]
    )
    customer_order_results.sort(key=_customer_order_sort_key)

    # Smart redirect: if exactly one result, go directly to edit page
    if count == 1 and sheds.count() == 1 and not customer_order_results:
        shed = sheds.first()
        return redirect("edit_shed", shed_id=shed.id)

    if count == 1 and loads.count() == 1 and not customer_order_results:
        load = loads.first()
        return redirect("review_load", load_id=load.id)

    if count == 1 and shade_structures.count() == 1 and not customer_order_results:
        structure = shade_structures.first()
        return redirect("edit_shade_structure", structure_id=structure.id)

    grouped_results = []
    if customer_order_results:
        grouped_results.append(
            {
                "heading": "Customer Orders by ETA",
                "results": customer_order_results[:50],
                "count": len(customer_order_results),
            }
        )

    grouped_results.extend(
        [
            {
                "heading": "Sheds",
                "results": [
                    _result(
                        "Shed",
                        shed,
                        shed.serial or "Unserialed Shed",
                        (
                            f"{shed.customer_code or 'No customer'} | "
                            f"{shed.width}x{shed.length} | {shed.get_status_display()}"
                            f"{_sold_status_changed_label(shed)}"
                        ),
                        reverse("edit_shed", args=[shed.id]),
                        [
                            {
                                "label": "Edit",
                                "url": reverse("edit_shed", args=[shed.id]),
                            },
                            _buildsheet_action(shed),
                        ],
                    )
                    for shed in sheds[:50]
                ],
                "count": sheds.count(),
            },
            {
                "heading": "Truck Loads",
                "results": [
                    _result(
                        "TruckLoad",
                        load,
                        f"{load.year} Load {load.load_number}",
                        (
                            f"Pickup: {load.pickup_date or 'TBD'} | "
                            f"Received: {load.received_date or 'Not received'}"
                        ),
                        reverse("review_load", args=[load.id]),
                    )
                    for load in loads[:50]
                ],
                "count": loads.count(),
            },
            {
                "heading": "Shade Structures",
                "results": [
                    _result(
                        "Shade Structure",
                        structure,
                        structure.serial or "Unserialed Shade Structure",
                        (
                            f"{structure.customer_code or 'No customer'} | "
                            f"{structure.width}x{structure.length} | "
                            f"{structure.get_structure_style_display()}"
                        ),
                        reverse("edit_shade_structure", args=[structure.id]),
                    )
                    for structure in shade_structures[:50]
                ],
                "count": shade_structures.count(),
            },
            {
                "heading": "Extra Load Items",
                "results": [
                    _result(
                        "Extra Item",
                        item,
                        f"{item.serial} - {item.name}" if item.serial else item.name,
                        (
                            f"{item.get_category_display()} | "
                            f"{item.customer_code or 'No customer'} | "
                            f"ETA: {_date_label(_estimated_arrival_date(item))} | "
                            f"{item.width or '?'}x{item.length or '?'} | "
                            f"Load: {item.load or 'Unassigned'}"
                        ),
                        (
                            reverse("review_load", args=[item.load_id])
                            if item.load_id
                            else reverse("loads")
                        ),
                    )
                    for item in extra_items[:50]
                ],
                "count": extra_items.count(),
            },
            {
                "heading": "Historical Inventory Items",
                "results": [
                    _result(
                        "Historical",
                        item,
                        item.serial_number,
                        (
                            f"{item.customer_code or 'No customer'} | "
                            f"{item.product_category or 'Unknown category'} | "
                            f"{item.raw_description or item.material or 'No description'}"
                        ),
                    )
                    for item in historical_items[:50]
                ],
                "count": historical_items.count(),
            },
        ]
    )
    grouped_results = [group for group in grouped_results if group["count"]]

    # Multiple results or no results: show search results page
    return render(
        request,
        "inventory/search_results.html",
        {
            "title": f"Search Results for '{query}'",
            "query": query,
            "results": sheds[:50],  # Backward-compatible context for older tests/templates.
            "grouped_results": grouped_results,
            "count": count,
            "show_empty": False,  # We have a query, so not empty state
        },
    )
