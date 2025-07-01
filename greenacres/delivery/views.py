from django.shortcuts import render


# Create your views here.
def index(request):
    """
    :return:
    """
    context = {}
    return render(request, 'delivery/index.html', context=context)


def make_load(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, 'delivery/make_load.html', context=context)
