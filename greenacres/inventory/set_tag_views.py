import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from inventory.models import NotificationDelivery
from inventory.services.set_tags import record_sale
from inventory.set_tag_forms import SetTagItemForm, SetTagSaleForm
from inventory.set_tag_models import SetTagCollection, SetTagItem
from webtools.listing_prices import (
    PRICE_SORTS,
    filter_by_website_price,
    order_by_website_price,
    parse_price_filter,
)


@login_required
def set_tag_list(request):
    items = SetTagItem.objects.select_related("collection")
    query = request.GET.get("q", "").strip()
    if query:
        items = items.filter(
            Q(description__icontains=query)
            | Q(item_number__icontains=query)
            | Q(ebms_po_number__icontains=query)
            | Q(ebms_invoice_number__icontains=query)
            | Q(color__icontains=query)
        )
    collection = request.GET.get("collection", "")
    if collection.isdigit():
        items = items.filter(collection_id=int(collection))
    state = request.GET.get("state", "available")
    if state == "available":
        items = items.filter(quantity_confirmed=True, quantity_available__gt=0)
        if not collection.isdigit():
            items = items.filter(
                Q(collection__isnull=True) | Q(collection__active=True)
            )
    elif state == "sold":
        items = items.filter(quantity_confirmed=True, quantity_available=0)
    elif state == "unknown":
        items = items.filter(quantity_confirmed=False)
    min_price = parse_price_filter(request.GET.get("min_price"))
    max_price = parse_price_filter(request.GET.get("max_price"))
    items = filter_by_website_price(
        items,
        minimum=min_price,
        maximum=max_price,
        regular_field="website_regular_price",
        sale_field="website_sale_price",
    )
    sort = request.GET.get("sort", "")
    if sort not in PRICE_SORTS:
        sort = ""
    items = order_by_website_price(
        items,
        sort,
        regular_field="website_regular_price",
        sale_field="website_sale_price",
        then=("description", "pk"),
    )
    page = Paginator(items, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "inventory/set_tags/list.html",
        {
            "title": "Set Tags / Set Invoices",
            "page_obj": page,
            "q": query,
            "state": state,
            "collection": collection,
            "collections": SetTagCollection.objects.all(),
            "min_price": "" if min_price is None else min_price,
            "max_price": "" if max_price is None else max_price,
            "sort": sort,
            "price_sorts": PRICE_SORTS.items(),
            "page_query": params.urlencode(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def set_tag_detail(request, pk):
    item = get_object_or_404(SetTagItem.objects.select_related("collection"), pk=pk)
    form = SetTagSaleForm(
        request.POST or None, item=item, initial={"submission_key": uuid.uuid4()}
    )
    if request.method == "POST" and form.is_valid():
        try:
            sale = record_sale(item_id=item.pk, user=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(
                request,
                f"Recorded {sale.quantity} sold; {sale.remaining_quantity} remaining.",
            )
            delivery = NotificationDelivery.objects.filter(
                event_key=f"set_tag_sold:{sale.pk}", channel="email"
            ).first()
            if delivery and delivery.status == NotificationDelivery.Status.FAILED:
                messages.warning(
                    request,
                    "Sale saved. Email delivery failed; an administrator can retry it from Set Tag sales.",
                )
            return redirect("set_tag_detail", pk=item.pk)
    sales = list(item.sales.select_related("sold_by")[:50])
    deliveries = {
        d.event_key: d
        for d in NotificationDelivery.objects.filter(
            event_key__in=[f"set_tag_sold:{s.pk}" for s in sales],
            channel="email",
        )
    }
    for sale in sales:
        sale.delivery = deliveries.get(f"set_tag_sold:{sale.pk}")
    return render(
        request,
        "inventory/set_tags/detail.html",
        {
            "title": item.description,
            "item": item,
            "form": form,
            "sales": sales,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def set_tag_edit(request, pk=None):
    if not request.user.is_staff:
        raise PermissionDenied
    item = get_object_or_404(SetTagItem, pk=pk) if pk else None
    form = SetTagItemForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        try:
            item = form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Set Tag saved.")
            return redirect("set_tag_detail", pk=item.pk)
    return render(
        request,
        "inventory/set_tags/edit.html",
        {
            "title": (
                "Edit Set Tag / Set Invoice" if item else "Add Set Tag / Set Invoice"
            ),
            "form": form,
        },
    )
