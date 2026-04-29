from django.shortcuts import render


def dashboard(request):
    return render(request, "pos/dashboard.html", {"title": "POS Dashboard"})


def delivery_calculator(request):
    return render(
        request,
        "pos/delivery_calculator.html",
        {"title": "Delivery Calculator"},
    )
