from collections import defaultdict

from django.shortcuts import render

from .models import LeadTime


def leadtime_index(request):
    lead_times = (
        LeadTime.objects.filter(manufacturer__active=True)
        .select_related("manufacturer")
        .order_by("manufacturer__name", "product_line")
    )

    # Group in backend to keep the template clean
    grouped = defaultdict(list)
    for item in lead_times:
        grouped[item.manufacturer].append(item)

    return render(
        request,
        "leadtime/leadtime_index.html",
        {
            "grouped_lead_times": dict(grouped),
        },
    )
