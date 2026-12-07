from django.shortcuts import redirect
from django.urls import reverse


def index(request):
    return redirect("/wiki/", permanent=True)


def ebms(request):
    return redirect("/wiki/ebms/", permanent=True)


def vendor_links(request):
    return redirect(f"{reverse('pos:lead_time_calculator')}?tab=vendor-links")


def crosscut_overview(request):
    return redirect("/wiki/crosscut/how-crosscut-works/", permanent=True)
