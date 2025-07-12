from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import LeadTime

@login_required()
def leadtime_index(request):
    """
    :param request:
    :return:
    """
    context = {
        # "BERGAR": get_object_or_404(LeadTime, vendor="BERGAR"),
        "BERGAR": LeadTime.objects.filter(vendor="BERGAR"),
        # "COULAN": get_object_or_404(LeadTime, vendor="COULAN"),
        "COULAN": LeadTime.objects.filter(vendor="COULAN"),
        # "LANSTR": get_object_or_404(LeadTime, vendor="LANSTR"),
        "LANSTR": LeadTime.objects.filter(vendor="LANSTR"),
    }
    return render(request, 'leadtime/leadtime_index.html', context=context)
