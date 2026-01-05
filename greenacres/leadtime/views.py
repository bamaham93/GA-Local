from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .models import LeadTime


def leadtime_index(request):
    lead_times = LeadTime.objects.all().order_by("vendor", "product_line")

    # Group in backend to keep the template clean
    grouped = defaultdict(list)
    for item in lead_times:
        grouped[item.get_vendor_display()].append(item)

    return render(
        request,
        "leadtime/leadtime_index.html",
        {
            "grouped_lead_times": dict(grouped),
        },
    )
