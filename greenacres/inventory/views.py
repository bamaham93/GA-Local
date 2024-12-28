from django.shortcuts import render, redirect
from .forms import ShedForm


# Create your views here.
def home(request):
    """
    :param request:
    :return:

    Inventory Page.
    """
    context = {
        'title': 'Inventory',
        'sheds': [{'serial_number': 'LS244250', 'size': '8x12', 'style': 'PCC'},
                  {'serial_number': 'LS244251', 'size': '8x16', 'style': 'PM'},
                  {'serial_number': 'LS244252', 'size': '12x24', 'style': 'PAF'},
                  {'serial_number': 'LS244253', 'size': '6x8', 'style': 'PC'},
                  ],
        'form': ShedForm,
    }
    return render(request, 'inventory/home.html', context=context)


def add_shed(request):
    """
    :param request:
    :return:
    """
    return redirect('home')


def wishlist(request):
    """
    :param request:
    :return:
    """
    context = {
        'title': 'Wish List',
        'form': ShedForm,
    }
    return render(request, 'inventory/wishlist.html', context=context)


def loads(request):
    """
    :param request:
    :return:
    """
    context = {
        'title': 'Truck Loads',
    }
    return render(request, 'inventory/loads.html', context=context)


def edit_shed(request, serial_number):
    """
    :param request:
    :return:
    """
    context = {
        'title': 'Edit Shed',
        'shed_serial': 'LS',
    }
    shed_serial_number = request.serial_number
    return render(request, 'inventory/edit_shed.html', context=context)


def delete_shed(request):
    """
    :param request:
    :return:
    """
    return redirect('home')
