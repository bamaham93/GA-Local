from django.shortcuts import render
from inventory.models import Shed

def sold_shed_report(request):
    year = request.GET.get("year")
    month = request.GET.get("month")

    sheds = Shed.objects.filter(status="sold")
    if year:
        sheds = sheds.filter(pickup_date__year=year)
    if month:
        sheds = sheds.filter(pickup_date__month=month)

    context = {
        "sheds": sheds.order_by("-pickup_date"),
        "year": year,
        "month": month,
    }
    return render(request, "reports/sold_report.html", context)
