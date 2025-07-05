from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from .forms import ShedForm
from .models import Shed, TruckLoad
from django.db.models import Q
from django.core import mail


# Create your views here.
@login_required()
def home(request):
    """
    :param request:
    :return:

    Inventory Page.
    """
    context = {
        'title': 'Inventory',
        'ordered_sheds': Shed.objects.filter(status='ordd'),
        'shed_list': Shed.objects.all().filter(status='inv').order_by('serial'),
        'inventory_count': Shed.objects.all().filter(status='inv').count(),
        'form': ShedForm,
    }
    return render(request, 'inventory/home.html', context=context)


@login_required()
def add_shed(request):
    """
    :param request:
    :return:
    """
    if request.method == 'POST':
        # print('POSTED!')
        form = ShedForm(request.POST)
        if form.is_valid():
            # print('VALIDATED!')
            # print(form.cleaned_data)
            form.save()
    return redirect('home')


@login_required()
def wishlist(request):
    """
    :param request:
    :return:
    """
    context = {
        'title': 'Wish List Page',
        'form': ShedForm,
        'inventory_count': Shed.objects.all().filter(status='inv').count(),
        'shed_list': Shed.objects.all().filter(status='wl'),
        'wishlist_count': Shed.objects.all().filter(status='wl').count(),
        'sheds_to_order': Shed.objects.all().filter(status='toord'),
        'to_order_count': Shed.objects.all().filter(status='toord').count(),
        'ordered_sheds': Shed.objects.all().filter(status='ordd'),
        'ordered_count': Shed.objects.all().filter(status='ordd').count(),
    }
    return render(request, 'inventory/wishlist.html', context=context)


@login_required()
def loads(request):
    """
    :param request:
    :return:
    """
    context = {
        'ready_to_load': Shed.objects.all().filter(Q(status='tl-r') | Q(status='toord')),
        'loaded_sheds': Shed.objects.all().filter(load__isnull=False),
        # 'loads': TruckLoad.objects.all(),
        'truck_loads': TruckLoad.objects.all()
    }
    return render(request, 'inventory/loads.html', context=context)


@login_required()
def edit_shed(request, serial_number):
    """
    :param serial_number:
    :param request:
    :return:
    """
    context = {
        'title': 'Edit Shed',
        'shed_serial': 'LS',
        'form': ShedForm()
    }
    shed_serial_number = request.serial_number
    return render(request, 'inventory/edit_shed.html', context=context)


@login_required()
def delete_shed(request):
    """
    :param request:
    :return:
    """
    return redirect('home')


@login_required()
def sold_sheds(request):
    context = {"sheds": Shed.objects.all().filter(status="sold")}
    return render(request, 'inventory/sold_sheds.html', context=context)


@login_required()
def sell_shed(request):
    """
    :param request:
    :return:

    This view is to move a shed from some other status to being sold, and to automate any actions that need to happen,
    e.g. send an email.
    """
    context = {}
    with mail.get_connection() as connection:
        mail.EmailMessage(
            "Shed Sold!",
            "$$$ We've sold this shed! $$$",
            "jacob@greenacres.info",
            "jacob@greenacres.info",
            "",
            "",
            "",
            "",
            "",

            "",
        )



        # send_mail(
        #     "Shed Sold!",
        #     "$$$ We've sold this shed! $$$",
        #     "jacob@greenacres.info",
        #     ["jacob@greenacres.info"],
        #     False,
        # )
    return render(request, redirect('home'))
