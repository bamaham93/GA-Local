from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import LeadTime
from collections import defaultdict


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
