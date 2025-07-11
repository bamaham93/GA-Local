from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import LeadTime

@login_required()
def leadtime_index(request):
    """
    :param request:
    :return:
    """
    # print(type(LeadTime))
    # print(LeadTime)
    print("About to run vendor query...")
    exists = LeadTime.objects.filter(vendor="BERGAR").exists()
    print("Exists?", exists)
    context = {
        "BERGAR": get_object_or_404(LeadTime, vendor="BERGAR"),
        "COULAN": get_object_or_404(LeadTime, vendor="COULAN"),
        # "LANSTR": get_object_or_404(LeadTime, vendor="LANSTR"),
    }
    return render(request, 'leadtime/leadtime_index.html', context=context)
