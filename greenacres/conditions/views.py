from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required


# Create your views here.
@login_required()
def index(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, "conditions/index.html", context=context)
