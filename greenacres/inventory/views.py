from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .forms import ShedForm
from .models import Shed, TruckLoad
from django.db.models import Q
from django.core import mail
from django.core.mail import send_mail
from .forms import ShedForm
from datetime import datetime
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.contrib import messages
from io import BytesIO
from .buildsheet_tool import Buildsheet, item_x_values, color_y_values, draw_color, format_dates
from django.http import FileResponse
import os
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import red, blue, green, white, black, yellow, orange
from PIL import Image
from django.urls import path
from django.http import Http404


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
            messages.success(request, "You have successfully created a shed!")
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
    shed = get_object_or_404(Shed, serial=serial_number)

    context = {
        'title': 'Edit Shed',
        'shed_serial': 'LS',
        # 'form': ShedForm(request.POST, instance=shed),
        'shed': shed,
        'shed_form': ShedForm(request.POST, instance=shed)
    }
    print('test')
    if request.method == "POST":
        print('test POST')
        form = ShedForm(request.POST, instance=shed)
        form.is_valid()
        form.save()
        redirect(f'edit_shed/<str:{serial_number}>')
    else:
        shed_form = ShedForm(instance=shed)
        context['shed_form'] = shed_form
        print('Test not post')
    return render(request, 'inventory/edit_shed.html', context=context)


@login_required()
def delete_shed(request, serial_number):
    """
    :param serial_number:
    :param request:
    :return:
    """
    shed = get_object_or_404(Shed, serial=serial_number)
    shed.delete()
    messages.success(request, f"You've deleted shed {serial_number}.")
    return redirect('home')


@login_required()
def to_order(request, serial_number):
    """
    :param request:
    :param serial_number:
    :return:
    """
    shed = get_object_or_404(Shed, serial=serial_number)
    shed.status = "toord"
    shed.save()
    print(f"{serial_number} has been marked 'to order'.")
    return redirect('wishlist')


@login_required()
def ordered_shed(request, serial_number):
    """
    :return:
    """
    shed = get_object_or_404(Shed, serial=serial_number)
    shed.status = "ordd"
    shed.save()
    print(f'Ordered {serial_number}')
    return redirect('wishlist')


@login_required()
def sold_sheds(request):
    context = {"sheds": Shed.objects.all().filter(status="sold")}
    return render(request, 'inventory/sold_sheds.html', context=context)


@login_required()
def sell_shed(request, serial_number):
    """
    :param request:
    :return:

    This view is to move a shed from some other status to being sold, and to automate any actions that need to happen,
    e.g. send an email.
    """
    context = {}
    if request.method == "POST":
        send_me_an_email(serial_number=serial_number)
    # print(f"You've found the sold shed link! You've pressed the button for {serial_number}")
    return render(request, 'inventory/sold_sheds.html')


@login_required()
def send_me_an_email(request, serial_number):
    """
    :param serial_number: Shed serial number that is used to ID specific sheds.
    :param request:
    :return:
    """
    shed = get_object_or_404(Shed, serial=serial_number)
    shed.status = "sold"
    shed.save()
    context = {
        'serial_number': serial_number
    }
    # Send basic text email
    # send_mail(
    #     'Hello from Postmark!',
    #     'This is a test email sent via Postmark.',
    #     'jacob@greenacres.info',
    #     ['jacob@greenacres.info'],
    #     fail_silently=False,
    # )

    # Send HTML Email: Load your HTML template and context
    html_content = render_to_string("emails/base_email.html", {"sender_name": "Jacob", "serial_number": serial_number,
                                                               "year": f"{datetime.year}"})
    text_content = strip_tags(html_content)  # Fallback plain-text version
    msg = EmailMultiAlternatives(
        subject=f"We've sold {serial_number}",
        body=text_content,
        from_email="jacob@greenacres.info",
        to=["jacob@greenacres.info"],
    )
    msg.attach_alternative(html_content, "text/html")
    msg.extra_headers = {
        "X-PM-Message-Stream": "shed-updates"
    }

    msg.send()
    messages.success(request, f"The team has been emailed about your sale of {serial_number}!")

    return render(request, 'inventory/send_email_test.html', context=context)


# @login_required()
# def create_shed_buildsheet(request, serial_number):
#     """
#     :param serial_number:
#     :param request:
#     :return:
#     """
#     shed = get_object_or_404(Shed, serial=serial_number)
#     bs = Buildsheet()
#     buffer = bs._import_t111_buildsheet()
#
#     context = {
#         'shed': shed,
#         'sheet': bs,
#         'buffer': buffer,
#     }
#
#     # Automatically downloads a file
#     # return FileResponse(buffer, as_attachment=True, filename="Buildsheet.pdf")
#     return render(request, 'inventory/create_buildsheet.html', context=context)


def filled_form(request, serial_number):
    shed = get_object_or_404(Shed, serial=serial_number)

    # Load your background JPG
    image_path = os.path.join("greenacres/inventory/T1-11 Build Sheet - Lantz_page-0001.jpg")
    img = Image.open(image_path)
    width, height = img.size  # Example: (2478, 3228)

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(width, height))

    # Draw the scanned form as background
    c.drawImage(ImageReader(image_path), 0, 0, width=width, height=height)

    # Draw static values (this could be replaced with dynamic values from a form/model)
    c.setFont("Helvetica", 50)

    if shed.load:
        c.drawString(1420, 3025, f"{shed.load.load_number}")

    # c.drawString(1420, 3025, "#50")  # Load Number
    # c.drawString(1900, 3025, "7/7/1899")  # Order Date
    if shed.order_date:
        c.drawString(1900, 3025, f"{format_dates(shed.order_date)}")

    c.setFillColor(white)
    c.rect(1802, 2922, 500, 75, 0, 1)
    c.setFillColor(black)
    # c.drawString(1825, 2925, "Serial Number")
    # c.drawString(1175, 2930, "Pickup")

    if shed.pickup_date:
        c.drawString(1175, 2930, f"{format_dates(shed.pickup_date)}")

    c.drawString(1825, 2925, f"{shed.serial}")

    # These will likely remain manual for now.
    # c.drawString(1175, 2840, "Sales Person")
    # c.drawString(1700, 2840, "Ordered By")
    # c.drawString(2165, 2840, "Checked By")


    # c.drawString(1175, 2760, "Customer ID")
    c.drawString(1175, 2760, f"{shed.customer_code}")
    # c.drawString(1175, 2680, "Shed Size")
    c.drawString(1175, 2680, f"{shed.width}x{shed.length}")

    # c.drawString(365, 2410, "12 in.") # Shed Wall Raise

    # Rectangles for color selections
    c.setFillColor(red)
    c.rect(*draw_color('black', 'siding'), 125, 70, fill=1, stroke=1)
    c.rect(*draw_color('buckskin', 'trim'), 125, 70, fill=1, stroke=1)
    c.rect(*draw_color('burnished_slate', 'shutters'), 125, 70, fill=1, stroke=1)
    c.rect(*draw_color('brown', 'doors'), 125, 70, fill=1, stroke=1)
    c.rect(*draw_color('cape_cod_gray', 'window_trim'), 125, 70, fill=1, stroke=1)

    # Misc sample rectangles
    c.rect(877, 2455, 125, 70, fill=0, stroke=1)  # Avocado Siding
    c.rect(1372, 1487, 125, 70, fill=0, stroke=1)  # White Window Trim
    c.rect(877, 1487, 125, 70, fill=0, stroke=1)  # White Trim
    c.rect(1372, 2455, 125, 70, fill=0, stroke=1)  # Avocado Window Trim

    c.save()
    buffer.seek(0)

    return FileResponse(buffer, content_type='application/pdf')

@login_required()
def shed_report(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, 'inventory/shed_report.html', context)
