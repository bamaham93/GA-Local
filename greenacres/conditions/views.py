from django.contrib.auth.decorators import login_required
from django.shortcuts import render


# Create your views here.
@login_required()
def index(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, "conditions/index.html", context=context)
