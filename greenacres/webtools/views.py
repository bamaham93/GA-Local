from django.shortcuts import render
from . import webtools_colab

# Create your views here.
def webtools_index(request):
    """
    :param request:
    :return:
    """
    context = {'shed_list': webtools_colab.run()}
    return render(request, 'webtools/webtools_index.html', context=context)

def calendar_formatter(request):
    """
    :param request:
    :return:
    """
    return render(request, 'webtools/calendar_formatter', context=context)