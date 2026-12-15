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


@login_required
def set_tag_list(request):
    items = SetTagItem.objects.select_related("collection").prefetch_related(
        "additional_collections"
    )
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
        items = items.filter(
            Q(collection_id=int(collection))
            | Q(additional_collections__pk=int(collection))
        )
    state = request.GET.get("state", "available")
    if state == "available":
        items = items.filter(quantity_confirmed=True, quantity_available__gt=0)
        if not collection.isdigit():
            items = items.filter(
                Q(collection__isnull=True, additional_collections__isnull=True)
                | Q(collection__active=True)
                | Q(additional_collections__active=True)
            )
    elif state == "sold":
        items = items.filter(quantity_confirmed=True, quantity_available=0)
    elif state == "unknown":
        items = items.filter(quantity_confirmed=False)
    page = Paginator(items.distinct(), 50).get_page(request.GET.get("page"))
    for item in page:
        memberships = {c.pk: c for c in item.additional_collections.all()}
        if item.collection_id:
            memberships[item.collection_id] = item.collection
        item.sale_collections = sorted(
            memberships.values(), key=lambda c: (c.name, c.pk)
        )
        if collection.isdigit():
            selected = memberships.get(int(collection))
            item.sale_tint = selected.highlight_color if selected else ""
        elif (
            item.collection_id
            and item.collection.active
            and item.collection.highlight_color
        ):
            item.sale_tint = item.collection.highlight_color
        else:
            item.sale_tint = next(
                (
                    c.highlight_color
                    for c in item.sale_collections
                    if c.active and c.highlight_color
                ),
                "",
            )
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
