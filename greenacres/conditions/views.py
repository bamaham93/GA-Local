from django.shortcuts import render, redirect

# Create your views here.
def index(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, 'conditions/index.html', context=context)
