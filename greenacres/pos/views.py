from django.http import HttpResponse
from django.shortcuts import render

from .models import ZipDeliveryRate


def dashboard(request):
    return render(request, "pos/dashboard.html", {"title": "POS Dashboard"})


def calculator(request):
    return render(request, "pos/calculator.html", {"title": "Calculator"})


def delivery_calculator(request):
    return render(
        request,
        "pos/delivery_calculator.html",
        {"title": "Delivery Calculator"},
    )


def zip_lookup(request):
    zip_code = request.GET.get("zip", "").strip()

    if not zip_code:
        return HttpResponse("")

    try:
        rate = ZipDeliveryRate.objects.get(zip_code=zip_code)
        rows = [
            (label, getattr(rate, field))
            for label, field in ZipDeliveryRate.price_fields()
        ]
    except ZipDeliveryRate.DoesNotExist:
        rate = None
        rows = []

    return render(
        request,
        "pos/partials/zip_lookup_results.html",
        {"zip_code": zip_code, "rate": rate, "rows": rows},
    )
