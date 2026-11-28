import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.signing import BadSignature
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST
from stores.decorators import management_required
from stores.helpers import get_default_store

from .buildsheet_tool import Buildsheet, legacy_element_key_for_option
from .buildsheet_text import dynamic_text_editor_fields
from .calendar_utils import (
    assign_load_calendar_dates,
    build_google_calendar_event_link,
    build_shed_calendar_details,
)
from .forms import (
    ExtraLoadItemForm,
    POShippingPdfImportForm,
    ShadeStructureForm,
    ShedCopyToOrderForm,
    ShedForm,
    ShedOptionFormSet,
    ShedSoldForm,
)
from .models import (
    BuildsheetLayout,
    BuildsheetLayoutAuditLog,
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistVariant,
    ExtraLoadItem,
    FloorplanPlacement,
    POShippingShedLink,
    ShadeStructure,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from .selectors import annotate_sold_status_changed_at
from .services.checklist_summaries import annotate_shed_checklist_summaries
from .services.duplicate_serials import annotate_duplicate_serial_conflicts
from .services.po_shipping_pdf import (
    POShippingPdfParseError,
    compare_po_shipping_link_options,
    compare_po_shipping_rows,
    extract_po_shipping_rows_from_pdf,
    is_ls_po_number,
    normalize_po_number,
    parse_snapshot_received_quantity,
    parse_snapshot_shipping_date,
    po_shipping_row_snapshot,
    record_received_po_quantities,
)
from .services.review_hub import (
    annotate_review_task_status,
    build_review_task_hub,
    filter_sheds_by_review,
    normalize_review_filter,
)

logger = logging.getLogger(__name__)
PO_SHED_LINK_SIGNING_SALT = "inventory.po_shipping_shed_link"


def _build_po_extra_load_item_initial(comparison, user):
    initial = {
        "name": comparison.row.title,
        "category": ExtraLoadItem.Category.FURNITURE,
        "notes": "Imported from PO shipping PDF.",
    }
    if comparison.row.primary_customer_code:
        initial["customer_code"] = comparison.row.primary_customer_code
        initial["notes"] = (
            f"{initial['notes']} Customer code: "
            f"{comparison.row.customer_code_summary}."
        )
    vendor_note = _po_vendor_note(comparison.row)
    if vendor_note:
        initial["notes"] = f"{initial['notes']} {vendor_note}"
    if comparison.row.shipping_date:
        initial["notes"] = (
            f"{initial['notes']} Shipping date: "
            f"{comparison.row.shipping_date.strftime('%m/%d/%Y')}."
        )
    line_notes = _po_report_line_notes(comparison.row)
    if line_notes:
        initial["notes"] = f"{initial['notes']}\n\nPO report lines:\n{line_notes}"
    if len(comparison.matching_loads) == 1:
        initial["load"] = comparison.matching_loads[0].id

    default_store = get_default_store(user)
    if default_store is not None:
        initial["store"] = default_store.id
    return initial


def _po_vendor_note(row):
    if row.vendor_name and row.vendor_code:
        return f"Vendor: {row.vendor_name} ({row.vendor_code})."
    if row.vendor_code:
        note = f"Vendor code did not match an app Manufacturer: {row.vendor_code}."
        if row.unmatched_vendor_product_summary:
            note = (
                f"{note} Raw vendor/product code: "
                f"{row.unmatched_vendor_product_summary}."
            )
        return note
    return ""


def _po_report_line_notes(row):
    line_notes = []
    for index, line in enumerate(row.lines, start=1):
        details = []
        if line.ordered:
            details.append(f"Qty: {line.ordered}")
        if line.customer_code:
            details.append(f"Customer Code: {line.customer_code}")
        if line.vendor_name and line.vendor_code:
            details.append(f"Vendor: {line.vendor_name} ({line.vendor_code})")
        elif line.vendor_code:
            details.append(f"Unmatched Vendor Code: {line.vendor_code}")
        if line.product_code:
            details.append(f"Product Code: {line.product_code}")
        if line.vendor_product_code and not line.vendor_name:
            details.append(
                "Raw Vendor/Product Code: "
                f"{''.join(line.vendor_product_code.split())}"
            )
        elif line.vendor_product_code:
            details.append(f"Vendor/Product Code: {line.vendor_product_code}")
        if line.shipping_date:
            details.append(f"ETA: {_date_short(line.shipping_date)}")
        if line.order_date:
            details.append(f"Order Date: {_date_short(line.order_date)}")
        if line.description:
            details.append(f"Description: {line.description}")
        if not details and line.source_text:
            details.append(f"Source: {line.source_text}")
        if details:
            line_notes.append(f"{index}. " + "; ".join(details))

    if not line_notes and row.source_text:
        for index, source_line in enumerate(row.source_text.splitlines(), start=1):
            line_notes.append(f"{index}. Source: {source_line}")
    return "\n".join(line_notes)


def _form_error_messages(form):
    return {
        field: [str(error) for error in errors]
        for field, errors in form.errors.items()
    }


def _date_short(value):
    if not value:
        return ""
    return f"{value.month}/{value.day}/{value.year}"


def _extra_load_item_json(item):
    load = item.load
    return {
        "id": item.id,
        "name": item.name,
        "serial": item.serial,
        "customer_code": item.customer_code,
        "display_name": item.serial or item.name,
        "load": str(load) if load else "",
        "load_url": reverse("review_load", args=[load.id]) if load else "",
        "load_pickup_date": _date_short(load.pickup_date) if load else "",
    }


def _sign_po_shed_link_payload(row):
    return signing.dumps(
        po_shipping_row_snapshot(row),
        salt=PO_SHED_LINK_SIGNING_SALT,
    )


def _load_po_shed_link_payload(value):
    try:
        payload = signing.loads(value, salt=PO_SHED_LINK_SIGNING_SALT, max_age=60 * 60)
    except BadSignature:
        raise ValueError("The PO link approval expired or was invalid.")

    if not isinstance(payload, dict):
        raise ValueError("The PO link approval payload was invalid.")

    po_number = str(payload.get("po_number") or "").strip().upper()
    normalized_po_number = normalize_po_number(po_number)
    if normalized_po_number != payload.get("normalized_po_number"):
        raise ValueError("The PO link approval payload did not match its PO number.")
    if not is_ls_po_number(po_number):
        raise ValueError("Only LS PO numbers can be linked to sheds.")
    return payload


def _po_shed_link_json(link):
    shed_url = reverse("edit_shed", args=[link.shed_id])
    return {
        "id": link.id,
        "po_number": link.po_number,
        "shed": link.shed.serial,
        "shed_url": shed_url,
        "shipping_date": _date_short(link.shipping_date),
    }


def _po_shed_link_error(message, status=400):
    return JsonResponse({"ok": False, "errors": {"__all__": [message]}}, status=status)


def _copy_shed_to_order(source_shed, customer_code: str) -> Shed:
    copied_field_names = [
        field.name
        for field in Shed._meta.concrete_fields
        if field.name
        not in {
            "id",
            "serial",
            "customer_code",
            "status",
            "load",
            "order_date",
            "pickup_date",
            "reviewed_by_1",
            "reviewed_at_1",
            "reviewed_by_2",
            "reviewed_at_2",
            "planner_assigned_deck",
            "website_url",
            "website_image_url",
            "contained_in_shed",
            "current_lot_zone",
            "current_lot_position",
        }
    ]
    copied_values = {name: getattr(source_shed, name) for name in copied_field_names}
    copied_values.update(
        {
            "serial": "",
            "customer_code": customer_code,
            "status": Shed.Status.TO_ORDER,
            "order_date": timezone.localdate(),
        }
    )

    new_shed = Shed.objects.create(**copied_values)
    ShedOptionAssignment.objects.bulk_create(
        [
            ShedOptionAssignment(
                shed=new_shed,
                option=assignment.option,
                quantity=assignment.quantity,
                note=assignment.note,
            )
            for assignment in source_shed.option_links.all()
        ]
    )
    return new_shed


def _checklist_target_and_category(obj):
    checklist_type = (
        getattr(obj, "checklist_type", ChecklistVariant.ORDERED_SHED)
        or ChecklistVariant.ORDERED_SHED
    )
    if isinstance(obj, Shed):
        return ChecklistTemplate.TargetType.SHED, obj.style, checklist_type
    if isinstance(obj, ShadeStructure):
        return (
            ChecklistTemplate.TargetType.SHADE_STRUCTURE,
            obj.structure_style,
            checklist_type,
        )
    if isinstance(obj, ExtraLoadItem):
        return (
            ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            obj.category,
            checklist_type,
        )
    return None, None, None


def _auto_assign_templates(obj):
    target_type, category_key, checklist_type = _checklist_target_and_category(obj)
    if not target_type or not category_key:
        return []

    auto_type = None
    if isinstance(obj, Shed) and obj.customer_code == "GAGA":
        auto_type = ChecklistVariant.STOCK_SHED
    elif isinstance(obj, Shed) and obj.is_kit:
        auto_type = ChecklistVariant.BUILD_ON_SITE
    if isinstance(obj, ShadeStructure) and obj.kit:
        auto_type = ChecklistVariant.CLW_STRUCTURE

    if not auto_type:
        return []

    template = ChecklistTemplate.objects.filter(
        target_type=target_type,
        category_key=category_key,
        checklist_type=auto_type,
        is_active=True,
    ).first()
    if not template:
        return []

    content_type = ContentType.objects.get_for_model(obj.__class__)
    ChecklistTemplateAssignment.objects.get_or_create(
        template=template,
        content_type=content_type,
        object_id=obj.id,
    )
    return [template]


def _assigned_templates_for_object(obj):
    target_type, category_key, checklist_type = _checklist_target_and_category(obj)
    if not target_type or not category_key:
        return []

    content_type = ContentType.objects.get_for_model(obj.__class__)
    templates = list(
        ChecklistTemplate.objects.filter(
            assignments__content_type=content_type,
            assignments__object_id=obj.id,
            is_active=True,
        )
        .prefetch_related("items")
        .distinct()
        .order_by("name")
    )
    if templates:
        return templates

    auto_templates = _auto_assign_templates(obj)
    if auto_templates:
        return list(
            ChecklistTemplate.objects.filter(
                id__in=[template.id for template in auto_templates]
            )
            .prefetch_related("items")
            .order_by("name")
        )

    fallback = (
        ChecklistTemplate.objects.filter(
            target_type=target_type,
            category_key=category_key,
            checklist_type=checklist_type,
            is_active=True,
        )
        .prefetch_related("items")
        .first()
    )
    return [fallback] if fallback else []


def _get_checklist_payload(obj):
    templates = [
        template for template in _assigned_templates_for_object(obj) if template
    ]
    if not templates:
        return {"templates": [], "items": []}

    template_items = []
    for template in templates:
        template_items.extend(list(template.items.all()))
    if not template_items:
        return {"templates": templates, "items": []}

    content_type = ContentType.objects.get_for_model(obj.__class__)
    existing_states = {
        state.template_item_id: state
        for state in ChecklistItemState.objects.filter(
            template_item__in=template_items,
            content_type=content_type,
            object_id=obj.id,
        )
    }

    missing_states = [
        ChecklistItemState(
            template_item=item,
            content_type=content_type,
            object_id=obj.id,
        )
        for item in template_items
        if item.id not in existing_states
    ]
    if missing_states:
        ChecklistItemState.objects.bulk_create(missing_states, ignore_conflicts=True)
        existing_states = {
            state.template_item_id: state
            for state in ChecklistItemState.objects.filter(
                template_item__in=template_items,
                content_type=content_type,
                object_id=obj.id,
            )
        }

    _auto_complete_photo_checklist_states(obj, template_items, existing_states)

    items = []
    for template in templates:
        for item in template.items.all():
            state = existing_states.get(item.id)
            items.append(
                {
                    "template_item_id": item.id,
                    "template_id": template.id,
                    "template_name": template.name,
                    "label": item.label,
                    "is_completed": bool(state and state.is_completed),
                    "completed_at": state.completed_at if state else None,
                    "completed_by": (
                        state.completed_by.username
                        if (state and state.completed_by_id)
                        else ""
                    ),
                }
            )

    return {"templates": templates, "items": items}


def _auto_complete_photo_checklist_states(obj, template_items, existing_states):
    if not isinstance(obj, Shed):
        return
    if obj.status != Shed.Status.INVENTORY or not obj.website_url:
        return

    auto_completed_at = timezone.now()
    for item in template_items:
        if "photo" not in item.label.lower():
            continue

        state = existing_states.get(item.id)
        if not state or state.is_completed:
            continue

        state.is_completed = True
        state.completed_at = auto_completed_at
        state.completed_by = None
        state.save(update_fields=["is_completed", "completed_at", "completed_by"])


def _checklist_model_map():
    return {
        ChecklistTemplate.TargetType.SHED: Shed,
        ChecklistTemplate.TargetType.SHADE_STRUCTURE: ShadeStructure,
        ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM: ExtraLoadItem,
    }


def _resolve_checklist_object(target_type, object_id):
    model = _checklist_model_map().get(target_type)
    if not model:
        return None
    return model.objects.filter(pk=object_id).first()


def _build_dashboard_row(target_type, obj):
    payload = _get_checklist_payload(obj)
    items = payload["items"]
    completed_count = sum(1 for item in items if item["is_completed"])
    load = getattr(obj, "load", None)
    assigned_template_ids = [template.id for template in payload["templates"]]
    _variant_labels = dict(ChecklistVariant.choices)
    available_templates = list(
        ChecklistTemplate.objects.filter(target_type=target_type, is_active=True)
        .order_by("name")
        .values("id", "name", "checklist_type")
    )
    for t in available_templates:
        t["checklist_type_label"] = _variant_labels.get(
            t["checklist_type"], t["checklist_type"]
        )
    return {
        "target_type": target_type,
        "object": obj,
        "template_names": [template.name for template in payload["templates"]],
        "assigned_template_ids": assigned_template_ids,
        "available_templates": available_templates,
        "items": items,
        "completed_count": completed_count,
        "open_count": len(items) - completed_count,
        "total_count": len(items),
        "load": load,
        "item_name": getattr(obj, "serial", "") or getattr(obj, "name", str(obj)),
    }


def _dashboard_groups(rows):
    groups = {}
    for row in rows:
        load = row["load"]
        key = load.id if load else f"no-load-{row['target_type']}-{row['object'].id}"
        if key not in groups:
            groups[key] = {"load": load, "rows": []}
        groups[key]["rows"].append(row)

    def sort_key(group):
        load = group["load"]
        if not load:
            return (1, "", 0)
        pickup = load.pickup_date.isoformat() if load.pickup_date else "9999-12-31"
        return (0, pickup, load.load_number)

    return sorted(groups.values(), key=sort_key)


def _is_truthy_param(value):
    return value.strip().lower() in {"1", "true", "yes", "on"} if value else False


# Create your views here.


@login_required()
def config_validation_lab(request):
    """Staff-only preview page for composable configuration validation warnings."""
    if (
        not getattr(settings, "ENABLE_CONFIG_VALIDATION_LAB", False)
        or not request.user.is_staff
    ):
        raise Http404()

    from .config_validators import (
        ShedConfigurationValidator,
        build_shed_configuration_context,
    )

    sheds = (
        Shed.objects.all()
        .prefetch_related("option_links__option", "options")
        .order_by("-id")[:25]
    )

    validator = ShedConfigurationValidator()
    rows = []
    for shed in sheds:
        context = build_shed_configuration_context(
            shed, option_assignments=shed.option_links.all()
        )
        failures = validator.validate(context)
        rows.append({"shed": shed, "failures": failures})

    return render(
        request,
        "inventory/config_validation_lab.html",
        {
            "title": "Config Validation Lab",
            "rows": rows,
            "feature_flag_enabled": True,
        },
    )


@login_required()
def home(request):
    """
    :param request:
    :return:

    Inventory Page.
    """
    active_review_filter = normalize_review_filter(request.GET.get("review"))
    inventory_sheds = filter_sheds_by_review(
        Shed.objects.filter(status=Shed.Status.INVENTORY)
        .order_by("serial")
        .select_related("reviewed_by_1", "reviewed_by_2")
        .prefetch_related("options"),
        active_review_filter,
    )
    shed_list = annotate_review_task_status(
        annotate_duplicate_serial_conflicts(
            annotate_shed_checklist_summaries(inventory_sheds)
        )
    )
    context = {
        "title": "Inventory",
        "ordered_sheds": Shed.objects.filter(status="ordd").prefetch_related("options"),
        "shed_list": shed_list,
        "inventory_count": Shed.objects.all().filter(status="inv").count(),
        "review_task_hub": build_review_task_hub(active_review_filter),
        "form": ShedForm(),
        "option_formset": ShedOptionFormSet(instance=Shed()),
    }
    return render(request, "inventory/home.html", context=context)


# @login_required
# def add_shed(request):
#     if request.method == "POST":
#         form = ShedForm(request.POST)
#         if form.is_valid():
#             shed = form.save()
#             messages.success(request, f"You have successfully created shed {shed.serial}!")
#             # Valid → redirect
#             return redirect("home")
#     else:
#         form = ShedForm()
#
#     # GET and invalid POST both end up here: render bound form (with errors if any)
#     return render(request, "inventory/add_shed.html", {"form": form})


@login_required
def add_shed(request):
    return redirect("wishlist")


@login_required
def wishlist(request):
    """Render wishlist data and process add-shed submissions from the modal form."""
    if request.method == "POST":
        form = ShedForm(request.POST)
        formset = ShedOptionFormSet(request.POST, instance=Shed(), parent_form=form)
        if form.is_valid() and formset.is_valid():
            shed = form.save()
            formset.instance = shed
            formset.save()
            messages.success(request, "You have successfully created a shed!")
            return redirect("wishlist")
    else:
        form = ShedForm()
        formset = ShedOptionFormSet(instance=Shed())

    active_review_filter = normalize_review_filter(request.GET.get("review"))
    audit_not_ordered_sheds = annotate_duplicate_serial_conflicts(
        Shed.objects.filter(status=Shed.Status.WISH_LIST)
        .order_by("status", "serial")
        .prefetch_related("options")
    )
    audit_not_loaded_sheds = annotate_duplicate_serial_conflicts(
        Shed.objects.filter(
            status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED],
            load__isnull=True,
        )
        .exclude(po_shipping_link__received_quantity__gt=0)
        .order_by("serial")
        .prefetch_related("options")
    )
    shed_list = annotate_review_task_status(
        annotate_duplicate_serial_conflicts(
            filter_sheds_by_review(
                Shed.objects.filter(status=Shed.Status.WISH_LIST)
                .order_by("serial")
                .select_related("reviewed_by_1", "reviewed_by_2")
                .prefetch_related("options"),
                active_review_filter,
            )
        )
    )
    sheds_to_order = annotate_review_task_status(
        annotate_duplicate_serial_conflicts(
            filter_sheds_by_review(
                Shed.objects.filter(status=Shed.Status.TO_ORDER)
                .exclude(po_shipping_link__received_quantity__gt=0)
                .order_by("serial")
                .select_related("reviewed_by_1", "reviewed_by_2", "load")
                .prefetch_related("options"),
                active_review_filter,
            )
        )
    )
    assigned_to_order_load_ids = [
        shed.load_id for shed in sheds_to_order if shed.load_id is not None
    ]
    to_order_load_choices = TruckLoad.objects.filter(
        Q(received_date__isnull=True) | Q(pk__in=assigned_to_order_load_ids),
    ).order_by("-year", "-load_number")
    ordered_sheds = annotate_review_task_status(
        annotate_duplicate_serial_conflicts(
            filter_sheds_by_review(
                Shed.objects.filter(status=Shed.Status.ORDERED)
                .exclude(po_shipping_link__received_quantity__gt=0)
                .order_by("serial")
                .select_related("reviewed_by_1", "reviewed_by_2", "load")
                .prefetch_related("options"),
                active_review_filter,
            )
        )
    )

    context = {
        "title": "Wish List Page",
        "form": form,
        "option_formset": formset,
        "show_add_shed_modal": request.method == "POST",
        "inventory_count": Shed.objects.all().filter(status="inv").count(),
        "shed_list": shed_list,
        "wishlist_count": Shed.objects.all().filter(status="wl").count(),
        "sheds_to_order": sheds_to_order,
        "to_order_load_choices": to_order_load_choices,
        "to_order_count": Shed.objects.all().filter(status="toord").count(),
        "ordered_sheds": ordered_sheds,
        "ordered_count": Shed.objects.all().filter(status="ordd").count(),
        "review_task_hub": build_review_task_hub(active_review_filter),
        "audit_not_ordered_sheds": audit_not_ordered_sheds,
        "audit_not_ordered_count": len(audit_not_ordered_sheds),
        "audit_not_loaded_sheds": audit_not_loaded_sheds,
        "audit_not_loaded_count": len(audit_not_loaded_sheds),
        "load_audit_total": len(audit_not_ordered_sheds)
        + len(audit_not_loaded_sheds),
    }
    return render(request, "inventory/wishlist.html", context=context)


@login_required()
@require_POST
def update_to_order_load(request, shed_id):
    shed = get_object_or_404(Shed, pk=shed_id, status=Shed.Status.TO_ORDER)
    if POShippingShedLink.objects.filter(
        shed=shed, received_quantity__gt=0
    ).exists():
        messages.error(
            request,
            "This shed has a received quantity on its PO and cannot be assigned to a load.",
        )
        return redirect(f"{reverse('wishlist')}#to-order-stage")
    load_id = (request.POST.get("load") or "").strip()
    if load_id:
        try:
            load = TruckLoad.objects.get(pk=int(load_id))
        except (TypeError, ValueError, TruckLoad.DoesNotExist):
            messages.error(request, "Select a valid unreceived load.")
            return redirect(f"{reverse('wishlist')}#to-order-stage")
        if load.received_date and load.pk != shed.load_id:
            messages.error(request, "Select a valid unreceived load.")
            return redirect(f"{reverse('wishlist')}#to-order-stage")
        shed.load = load
        shed.pickup_date = load.pickup_date
        shed.save(update_fields=["load", "pickup_date"])
        messages.success(request, f"Assigned {shed.serial} to {load}.")
    else:
        shed.load = None
        shed.pickup_date = None
        shed.planner_assigned_deck = None
        shed.save(update_fields=["load", "pickup_date", "planner_assigned_deck"])
        messages.success(request, f"Cleared load assignment for {shed.serial}.")

    return redirect(f"{reverse('wishlist')}#to-order-stage")


@login_required()
def loads(request):
    """
    Show only loads with a pickup date.
    Default: scheduled (pickup set AND not received).
    Supports ?scope=all|scheduled|received and optional ?year=YYYY.
    """
    scope = (request.GET.get("scope") or "scheduled").lower()
    year_param = request.GET.get("year")

    qs = TruckLoad.objects.all()

    if year_param:
        try:
            qs = qs.filter(year=int(year_param))
        except (TypeError, ValueError):
            pass

    if scope == "received":
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=False)
    elif scope in ("open", "scheduled"):
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"
    elif scope == "all":
        qs = qs.filter(pickup_date__isnull=False)
    else:
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"

    # Order newest first; prefetch sheds and shade structures for template loop
    qs = qs.order_by("-year", "-load_number").prefetch_related(
        Prefetch(
            "shed_set",
            queryset=Shed.objects.prefetch_related("options", "contained_items"),
        ),
        "shade_structures",
        "extra_load_items__contained_in_sheds",
        "shed_shipment_parts__contained_in_sheds",
        "shed_shipment_parts__shed",
    )

    # ------------------------------------------------------------------ #
    # Pre-compute the Google Calendar date for each load.                 #
    #                                                                      #
    # Events are placed on the Monday *following* the load's pickup week. #
    # When multiple loads share the same pickup week, they are offset by   #
    # sequential load_number: 1st load → Monday, 2nd → Tuesday, etc.      #
    # ------------------------------------------------------------------ #
    # Evaluate the queryset once so we can iterate it twice.
    truck_loads = list(qs)

    assign_load_calendar_dates(truck_loads)

    def _parse_dimension(value):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    def _count_incomplete_checklist_tasks(obj):
        payload = _get_checklist_payload(obj) or {}
        return sum(
            1 for item in payload.get("items", []) if not item.get("is_completed")
        )

    for load in truck_loads:
        widest_width = 0
        total_length = 0
        total_items = 0
        incomplete_checklist_tasks = 0

        # _calendar_date is set above for any load with a pickup_date.
        cal_date = getattr(load, "_calendar_date", None)

        # Process sheds
        for shed in load.shed_set.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(shed)
            # Generate Google Calendar URLs for each shed (Elk and Marietta formats)
            shed_date = shed.pickup_date or load.pickup_date
            if shed_date:
                shed_details = build_shed_calendar_details(
                    shed,
                    load=load,
                    contained_in_serial=(
                        shed.contained_in_shed.serial
                        if shed.contained_in_shed_id
                        else None
                    ),
                )

                # Build Elk calendar title
                ned_str = "NED" if shed.NED else ""
                paint_str = "P" if shed.siding_painted else "V"
                kit_str = "~KIT" if shed.is_kit else ""
                pickup_str = (
                    shed.pickup_date.strftime("%m/%d/%Y") if shed.pickup_date else "TBD"
                )

                elk_title = (
                    f"{shed.serial}~{shed.width}x{shed.length}{ned_str}{paint_str}"
                    f"{shed.display_abbreviation()}{kit_str}~{shed.customer_code}~f/d {pickup_str}~JMM"
                )

                # Build Marietta calendar title
                marietta_title = (
                    f"Shed~{shed.customer_code}~{shed.width}x{shed.length}{ned_str}{paint_str}"
                    f"{shed.display_abbreviation()}{kit_str}~JMM"
                )

                try:
                    shed.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details=shed_details,
                        location="",
                        all_day=True,
                    )
                    shed.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details=shed_details,
                        location="",
                        all_day=True,
                    )
                except (ValueError, TypeError):
                    shed.elk_calendar_url = None
                    shed.marietta_calendar_url = None
            else:
                shed.elk_calendar_url = None
                shed.marietta_calendar_url = None

            # Exclude items that are physically contained in another shed
            # from load footprint calculations to avoid double-counting.
            if shed.contained_in_shed_id:
                continue
            try:
                width = int(shed.width)
                length = int(shed.length)
            except (TypeError, ValueError):
                continue
            widest_width = max(widest_width, width)
            total_length += length

            for contained_shed in shed.contained_items.all():
                contained_shed_date = contained_shed.pickup_date or load.pickup_date
                if contained_shed_date:
                    contained_shed_details = build_shed_calendar_details(
                        contained_shed,
                        load=load,
                        contained_in_serial=shed.serial,
                    )

                    contained_ned_str = "NED" if contained_shed.NED else ""
                    contained_paint_str = "P" if contained_shed.siding_painted else "V"
                    contained_pickup_str = (
                        contained_shed.pickup_date.strftime("%m/%d/%Y")
                        if contained_shed.pickup_date
                        else "TBD"
                    )
                    contained_elk_title = (
                        f"{contained_shed.serial}~{contained_shed.width}x{contained_shed.length}"
                        f"{contained_ned_str}{contained_paint_str}"
                        f"{contained_shed.display_abbreviation()}~KIT~"
                        f"{contained_shed.customer_code or 'N/A'}~f/d {contained_pickup_str}~JMM"
                    )
                    contained_marietta_title = (
                        f"Shed~{contained_shed.customer_code or 'N/A'}~"
                        f"{contained_shed.width}x{contained_shed.length}"
                        f"{contained_ned_str}{contained_paint_str}"
                        f"{contained_shed.display_abbreviation()}~KIT~JMM"
                    )
                    try:
                        contained_shed.elk_calendar_url = build_google_calendar_event_link(
                            title=contained_elk_title,
                            start=cal_date,
                            end=cal_date,
                            details=contained_shed_details,
                            location="",
                            all_day=True,
                        )
                        contained_shed.marietta_calendar_url = (
                            build_google_calendar_event_link(
                                title=contained_marietta_title,
                                start=cal_date,
                                end=cal_date,
                                details=contained_shed_details,
                                location="",
                                all_day=True,
                            )
                        )
                    except (ValueError, TypeError):
                        contained_shed.elk_calendar_url = None
                        contained_shed.marietta_calendar_url = None
                else:
                    contained_shed.elk_calendar_url = None
                    contained_shed.marietta_calendar_url = None
                if contained_shed.load_id == load.id:
                    continue
                total_items += 1
                incomplete_checklist_tasks += _count_incomplete_checklist_tasks(
                    contained_shed
                )

        # Process shade structures
        for structure in load.shade_structures.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(structure)
            # Generate Google Calendar URLs for shade structures
            structure_date = structure.order_date or load.pickup_date
            if structure_date:
                structure_details = (
                    f"Customer: {structure.customer_code}\n"
                    if structure.customer_code
                    else ""
                )
                structure_details += (
                    f"Type: {structure.get_structure_style_display()}\n"
                )
                structure_details += f"Shape: {structure.get_shape_display()}"

                # Build Elk calendar title for shade structure
                kit_str = "~KIT" if structure.kit else ""
                # Use kit dimensions if available for display
                display_width = (
                    structure.kit_width
                    if (structure.kit and structure.kit_width)
                    else structure.width
                )
                display_length = (
                    structure.kit_length
                    if (structure.kit and structure.kit_length)
                    else structure.length
                )
                pickup_str = (
                    structure.order_date.strftime("%m/%d/%Y")
                    if structure.order_date
                    else "TBD"
                )

                elk_title = (
                    f"{structure.serial}~{display_width}x{display_length}"
                    f"{kit_str}~{structure.customer_code or 'N/A'}~f/d {pickup_str}~JMM"
                )

                # Build Marietta calendar title for shade structure
                marietta_title = (
                    f"Shade~{structure.customer_code or 'N/A'}~{display_width}x{display_length}"
                    f"{kit_str}~JMM"
                )

                try:
                    structure.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details=structure_details,
                        location="",
                        all_day=True,
                    )
                    structure.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details=structure_details,
                        location="",
                        all_day=True,
                    )
                except (ValueError, TypeError):
                    structure.elk_calendar_url = None
                    structure.marietta_calendar_url = None
            else:
                structure.elk_calendar_url = None
                structure.marietta_calendar_url = None

            # Exclude shade structures shipped inside another shed from the
            # trailer footprint math.
            if structure.contained_in_shed_id:
                continue
            try:
                width = (
                    int(structure.kit_width)
                    if (structure.kit and structure.kit_width)
                    else int(structure.width)
                )
                length = (
                    int(structure.kit_length)
                    if (structure.kit and structure.kit_length)
                    else int(structure.length)
                )
            except (TypeError, ValueError):
                continue
            widest_width = max(widest_width, width)
            total_length += length

        for extra_item in load.extra_load_items.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(extra_item)
            item_date = load.pickup_date
            if item_date:
                item_details = [f"Item: {extra_item.name}"]
                if load.notes:
                    item_details.append(f"Load Notes: {load.notes}")
                if extra_item.notes:
                    item_details.append(f"Item Notes: {extra_item.notes}")

                elk_title = (
                    f"{extra_item.serial or extra_item.name}"
                    f"~{extra_item.width}x{extra_item.length}~OTHER~{extra_item.name}"
                )
                marietta_title = (
                    f"Other~{extra_item.serial or extra_item.name}"
                    f"~{extra_item.width}x{extra_item.length}~{extra_item.name}~JMM"
                )

                try:
                    extra_item.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details="\n".join(item_details),
                        location="",
                        all_day=True,
                    )
                    extra_item.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details="\n".join(item_details),
                        location="",
                        all_day=True,
                    )
                except (TypeError, ValueError):
                    extra_item.elk_calendar_url = None
                    extra_item.marietta_calendar_url = None
            else:
                extra_item.elk_calendar_url = None
                extra_item.marietta_calendar_url = None

            if not extra_item.on_deck:
                continue
            width = _parse_dimension(extra_item.width)
            length = _parse_dimension(extra_item.length)
            if width is not None:
                widest_width = max(widest_width, width)
            if length is not None:
                total_length += length

        for shed_part in load.shed_shipment_parts.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(shed_part)
            if not shed_part.on_deck:
                continue
            try:
                width = int(shed_part.width)
                length = int(shed_part.length)
            except (TypeError, ValueError):
                continue
            widest_width = max(widest_width, width)
            total_length += length

        if total_length:
            width_segment = f"{widest_width} wide " if widest_width else ""
            load.elk_calendar_header = f"Load: #{load.year}-{load.load_number} {width_segment}{total_length} ft"
        else:
            load.elk_calendar_header = None
        load.summary_widest_width = widest_width
        load.summary_total_feet = total_length
        load.summary_item_count = total_items
        load.summary_incomplete_checklist_tasks = incomplete_checklist_tasks

        # Generate Google Calendar URL for the load
        if cal_date and load.elk_calendar_header:
            try:
                load.google_calendar_url = build_google_calendar_event_link(
                    title=load.elk_calendar_header,
                    start=cal_date,
                    end=cal_date,
                    details=f"Load Details:\n{load.notes or 'No notes'}",
                    location="",
                    all_day=True,
                )
            except (ValueError, TypeError):
                load.google_calendar_url = None
        else:
            load.google_calendar_url = None

    context = {
        "ready_to_load": Shed.objects.filter(
            status__in=["toord", "ordd"]
        )
        .exclude(po_shipping_link__received_quantity__gt=0)
        .prefetch_related("options"),
        "loaded_sheds": Shed.objects.filter(load__isnull=False).prefetch_related(
            "options"
        ),
        "truck_loads": truck_loads,
        "loads": truck_loads,  # back-compat if template uses 'loads'
        "years": TruckLoad.objects.values_list("year", flat=True)
        .distinct()
        .order_by("-year"),
        "active_year": (
            int(year_param) if (year_param and year_param.isdigit()) else None
        ),
        "scope": scope,
    }
    return render(request, "inventory/loads.html", context=context)


@login_required()
def edit_shed(request, shed_id):
    shed = get_object_or_404(
        Shed.objects.prefetch_related("option_links__option"), pk=shed_id
    )
    po_shipping_link = POShippingShedLink.objects.filter(shed=shed).first()
    po_shipping_option_matches = (
        compare_po_shipping_link_options(po_shipping_link) if po_shipping_link else []
    )
    if request.method == "POST":
        form = ShedForm(request.POST, instance=shed)
        formset = ShedOptionFormSet(request.POST, instance=shed, parent_form=form)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, "Saved shed and applied options.")
            return redirect("edit_shed", shed_id=shed_id)
        else:
            # 🔍 DEBUG: log what went wrong
            logger.debug("=== ShedForm errors ===")
            logger.debug("%s", form.errors)
            logger.debug("=== ShedOptionFormSet non-form errors ===")
            logger.debug("%s", formset.non_form_errors())
            logger.debug("=== ShedOptionFormSet per-form errors ===")
            for i, f in enumerate(formset.forms):
                logger.debug("Form %d errors: %s", i, f.errors)
    else:
        form = ShedForm(instance=shed)
        formset = ShedOptionFormSet(instance=shed)

    return render(
        request,
        "inventory/edit_shed.html",
        {
            "shed_form": form,
            "option_formset": formset,
            "shed": shed,
            "po_shipping_link": po_shipping_link,
            "po_shipping_option_matches": po_shipping_option_matches,
            "duplicate_serial_conflicts": annotate_duplicate_serial_conflicts([shed])[
                0
            ].duplicate_serial_conflicts,
            "title": "Edit Shed",
        },
    )


@login_required()
@require_POST
def delete_shed(request, shed_id):
    """
    Delete a shed with confirmation.
    Requires POST request to prevent accidental deletions.

    :param shed_id: ID of the shed to delete
    :param request: HTTP request
    :return: Redirect to home page
    """
    shed = get_object_or_404(Shed, pk=shed_id)
    shed._status_changed_by = request.user
    shed.delete()
    messages.success(request, f"You've deleted shed {shed.serial}.")
    return redirect("home")


@login_required()
def to_order(request, shed_id):
    """
    :param request:
    :param shed_id:
    :return:
    """
    shed = get_object_or_404(Shed, pk=shed_id)
    shed.status = "toord"
    shed._status_changed_by = request.user
    shed.save()
    logger.info(f"{shed.serial} has been marked 'to order' by {request.user}.")
    return redirect("wishlist")


@login_required()
def ordered_shed(request, shed_id):
    """
    :return:
    """
    shed = get_object_or_404(Shed, pk=shed_id)
    shed.status = "ordd"
    shed._status_changed_by = request.user
    shed.save()
    logger.info(f"Ordered {shed.serial} by {request.user}.")
    return redirect("wishlist")


@login_required()
@require_POST
@transaction.atomic
def copy_shed_to_order(request, shed_id):
    """
    Create a new To Order shed from an existing shed's structure and options.
    """
    source_shed = get_object_or_404(
        Shed.objects.prefetch_related("option_links__option"), pk=shed_id
    )
    form = ShedCopyToOrderForm(request.POST)

    if form.is_valid():
        new_shed = _copy_shed_to_order(
            source_shed, form.cleaned_data["customer_code"]
        )
        messages.success(
            request,
            (
                f"Created {new_shed.serial} as a copy of {source_shed.serial} "
                "and marked it To Order."
            ),
        )
        return redirect("edit_shed", shed_id=new_shed.pk)

    messages.error(request, "Customer code is required to order a copy.")
    return redirect("edit_shed", shed_id=source_shed.pk)


@login_required()
def sold_sheds(request):
    active_review_filter = normalize_review_filter(request.GET.get("review"))
    sheds = annotate_review_task_status(
        filter_sheds_by_review(
            annotate_sold_status_changed_at(
                Shed.objects.filter(status=Shed.Status.SOLD)
            )
            .order_by("serial")
            .select_related("reviewed_by_1", "reviewed_by_2")
            .prefetch_related("options"),
            active_review_filter,
        )
    )
    context = {
        "sheds": sheds,
        "review_task_hub": build_review_task_hub(active_review_filter),
    }
    return render(request, "inventory/sold_sheds.html", context=context)


@login_required()
@require_POST
def sell_shed(request, shed_id):
    """
    Mark a shed as sold with customer code.
    Handles POST requests from the modal form.
    Email notification is sent via signal.

    HTMX requests receive:
      - Success: empty 204 response with HX-Redirect header to /inventory/
      - Validation error: 422 HTML fragment to swap into the modal body
    Non-HTMX requests retain the legacy JSON contract for backwards compatibility.
    """
    shed = get_object_or_404(Shed, pk=shed_id)
    form = ShedSoldForm(request.POST)

    if form.is_valid():
        # Customer code is required
        shed.customer_code = form.cleaned_data["customer_code"]

        # Mark as sold
        shed.status = Shed.Status.SOLD
        shed._status_changed_by = request.user
        shed.save()
        from inventory.services.operational_notifications import (
            send_sold_shed_native_email,
            track_sold_email,
        )

        event_key = getattr(shed, "_sale_notification_event_key", None)
        track_sold_email(event_key)
        native_email_result = send_sold_shed_native_email(
            event_key, shed, user=request.user
        )

        messages.success(
            request,
            f"Shed {shed.serial} ({shed.customer_code}) has been marked sold.",
        )
        if native_email_result.get("accepted"):
            messages.success(
                request,
                (
                    "Sold-shed email sent to "
                    f"{native_email_result.get('target', '')}."
                ),
            )
        if native_email_result.get("attempted") and not native_email_result.get(
            "accepted"
        ):
            messages.warning(
                request,
                (
                    "Shed was marked sold, but the native SMTP email failed: "
                    f"{native_email_result.get('message')}"
                ),
            )

        if request.headers.get("HX-Request"):
            response = HttpResponse(status=204)
            trigger_payload = {"shedSold": {"redirectUrl": reverse("home")}}
            response["HX-Trigger"] = json.dumps(trigger_payload)
            return response

        payload = {
            "success": True,
            "redirect_url": request.build_absolute_uri(reverse("home")),
            "native_email": native_email_result,
        }
        return JsonResponse(payload)

    if request.headers.get("HX-Request"):
        return render(
            request,
            "inventory/partials/sell_shed_form_body.html",
            {"form": form, "shed_id": shed_id},
            status=422,
        )

    return JsonResponse({"success": False, "errors": form.errors}, status=400)


@login_required()
def checklists(request):
    sheds = list(Shed.objects.select_related("load"))
    structures = list(ShadeStructure.objects.select_related("load"))
    extras = list(ExtraLoadItem.objects.select_related("load"))

    rows = []
    rows.extend(
        _build_dashboard_row(ChecklistTemplate.TargetType.SHED, shed) for shed in sheds
    )
    rows.extend(
        _build_dashboard_row(ChecklistTemplate.TargetType.SHADE_STRUCTURE, structure)
        for structure in structures
    )
    rows.extend(
        _build_dashboard_row(ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM, item)
        for item in extras
    )

    checklist_type_filter = request.GET.get("checklist_type", "")
    step_filter = request.GET.get("step", "").strip().lower()
    show_completed = _is_truthy_param(request.GET.get("show_completed", ""))
    status_filter = request.GET.get("step_status")
    if status_filter is None:
        status_filter = "all" if show_completed else "open"

    if checklist_type_filter:
        rows = [
            row
            for row in rows
            if getattr(row["object"], "checklist_type", "") == checklist_type_filter
        ]

    if step_filter:
        rows = [
            row
            for row in rows
            if any(step_filter in item["label"].lower() for item in row["items"])
        ]

    if status_filter == "open":
        rows = [
            row
            for row in rows
            if any(not item["is_completed"] for item in row["items"])
        ]
    elif status_filter == "complete":
        rows = [
            row
            for row in rows
            if row["items"] and all(item["is_completed"] for item in row["items"])
        ]

    groups = _dashboard_groups(rows)
    context = {
        "groups": groups,
        "total_rows": len(rows),
        "completed_rows": sum(
            1
            for row in rows
            if row["total_count"] and row["completed_count"] == row["total_count"]
        ),
        "checklist_type_choices": ChecklistVariant.choices,
        "selected_checklist_type": checklist_type_filter,
        "selected_step": request.GET.get("step", ""),
        "selected_show_completed": show_completed,
    }
    return render(request, "inventory/checklists.html", context)


@login_required
@require_GET
def checklist_row(request, target_type, object_id):
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/partials/checklist_row.html", {"row": row})


@login_required
@require_GET
def checklist_detail(request, target_type, object_id):
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/checklist_detail.html", {"row": row})


@login_required
@require_POST
def checklist_assign_template(request, target_type, object_id):
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    template_id = request.POST.get("template_id", "")
    if not template_id.isdigit():
        return JsonResponse({"error": "Invalid checklist template."}, status=400)

    template = ChecklistTemplate.objects.filter(
        id=int(template_id),
        target_type=target_type,
        is_active=True,
    ).first()
    if not template:
        return JsonResponse({"error": "Invalid checklist template."}, status=400)

    content_type = ContentType.objects.get_for_model(obj.__class__)
    ChecklistTemplateAssignment.objects.get_or_create(
        template=template,
        content_type=content_type,
        object_id=obj.id,
        defaults={"created_by": request.user},
    )

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/partials/checklist_row.html", {"row": row})


@login_required
@require_POST
def checklist_remove_template(request, target_type, object_id, template_id):
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    content_type = ContentType.objects.get_for_model(obj.__class__)
    ChecklistTemplateAssignment.objects.filter(
        template_id=template_id,
        content_type=content_type,
        object_id=obj.id,
    ).delete()

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/partials/checklist_row.html", {"row": row})


@login_required
@require_POST
def checklist_set_item(request, target_type, object_id, template_item_id):
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    payload = _get_checklist_payload(obj)
    valid_item_ids = {item["template_item_id"] for item in payload["items"]}
    if template_item_id not in valid_item_ids:
        return JsonResponse(
            {"error": "Checklist item not configured for this object."}, status=400
        )

    desired_state = request.POST.get("is_completed") == "true"
    content_type = ContentType.objects.get_for_model(obj.__class__)
    state, _ = ChecklistItemState.objects.get_or_create(
        template_item_id=template_item_id,
        content_type=content_type,
        object_id=obj.id,
    )
    state.is_completed = desired_state
    if state.is_completed:
        state.completed_at = timezone.now()
        state.completed_by = request.user
    else:
        state.completed_at = None
        state.completed_by = None
    state.save(update_fields=["is_completed", "completed_at", "completed_by"])

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/partials/checklist_row.html", {"row": row})


@login_required
@require_POST
def checklist_bulk_update(request):
    """
    Error response contract for checklist dashboard endpoints:
    - invalid target_type -> 400 JSON {"error": "Invalid checklist target."}
    - non-existent object_id -> 404 JSON {"error": "Checklist object not found."}
    - non-template item IDs -> 400 JSON {"error": "Checklist item not configured for this object."}
    """
    target_type = request.POST.get("target_type", "")
    object_id = request.POST.get("object_id")
    desired_state = request.POST.get("bulk_state") == "true"

    if not object_id or not object_id.isdigit():
        return JsonResponse({"error": "Invalid checklist object."}, status=400)

    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, int(object_id))
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    payload = _get_checklist_payload(obj)
    valid_item_ids = {item["template_item_id"] for item in payload["items"]}
    raw_item_ids = request.POST.getlist("item_ids")
    parsed_item_ids = {int(item_id) for item_id in raw_item_ids if item_id.isdigit()}

    if parsed_item_ids - valid_item_ids:
        return JsonResponse(
            {"error": "Checklist item not configured for this object."}, status=400
        )

    selected_ids = parsed_item_ids & valid_item_ids
    if not selected_ids:
        row = _build_dashboard_row(target_type, obj)
        return render(request, "inventory/partials/checklist_row.html", {"row": row})

    content_type = ContentType.objects.get_for_model(obj.__class__)
    ChecklistItemState.objects.filter(
        template_item_id__in=selected_ids,
        content_type=content_type,
        object_id=obj.id,
    ).update(
        is_completed=desired_state,
        completed_at=timezone.now() if desired_state else None,
        completed_by=request.user if desired_state else None,
    )

    row = _build_dashboard_row(target_type, obj)
    return render(request, "inventory/partials/checklist_row.html", {"row": row})


@login_required
def checklist_data(request, target_type, object_id):
    model_map = {
        ChecklistTemplate.TargetType.SHED: Shed,
        ChecklistTemplate.TargetType.SHADE_STRUCTURE: ShadeStructure,
        ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM: ExtraLoadItem,
    }
    model = model_map.get(target_type)
    if not model:
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = get_object_or_404(model, pk=object_id)
    payload = _get_checklist_payload(obj)
    items = payload["items"]

    completed_count = sum(1 for item in items if item["is_completed"])
    return JsonResponse(
        {
            "template_name": (
                payload["templates"][0].name if payload["templates"] else ""
            ),
            "template_names": [template.name for template in payload["templates"]],
            "target_type": target_type,
            "object_id": object_id,
            "items": items,
            "completed_count": completed_count,
            "total_count": len(items),
        }
    )


@login_required
@require_POST
def checklist_toggle(request, target_type, object_id, template_item_id):
    model_map = {
        ChecklistTemplate.TargetType.SHED: Shed,
        ChecklistTemplate.TargetType.SHADE_STRUCTURE: ShadeStructure,
        ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM: ExtraLoadItem,
    }
    model = model_map.get(target_type)
    if not model:
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = get_object_or_404(model, pk=object_id)
    payload = _get_checklist_payload(obj)
    valid_item_ids = {item["template_item_id"] for item in payload["items"]}
    if template_item_id not in valid_item_ids:
        return JsonResponse(
            {"error": "Checklist item not configured for this object."}, status=400
        )

    content_type = ContentType.objects.get_for_model(model)
    state, _ = ChecklistItemState.objects.get_or_create(
        template_item_id=template_item_id,
        content_type=content_type,
        object_id=obj.id,
    )
    state.is_completed = not state.is_completed
    if state.is_completed:
        state.completed_at = timezone.now()
        state.completed_by = request.user
    else:
        state.completed_at = None
        state.completed_by = None
    state.save(update_fields=["is_completed", "completed_at", "completed_by"])

    return JsonResponse(
        {
            "template_item_id": template_item_id,
            "is_completed": state.is_completed,
            "completed_at": (
                state.completed_at.isoformat() if state.completed_at else None
            ),
            "completed_by": (
                state.completed_by.username if state.completed_by_id else ""
            ),
        }
    )


@login_required
@require_GET
def checklist_panel_fragment(request, target_type, object_id):
    """Return a compact checklist panel HTML fragment for embedding in load views."""
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    payload = _get_checklist_payload(obj)
    items = payload["items"]
    completed_count = sum(1 for item in items if item["is_completed"])
    return render(
        request,
        "inventory/partials/checklist_panel.html",
        {
            "target_type": target_type,
            "object_id": object_id,
            "items": items,
            "completed_count": completed_count,
            "total_count": len(items),
        },
    )


@login_required
@require_POST
def checklist_panel_toggle(request, target_type, object_id, template_item_id):
    """Toggle a checklist item and return the updated compact panel fragment."""
    if target_type not in _checklist_model_map():
        return JsonResponse({"error": "Invalid checklist target."}, status=400)

    obj = _resolve_checklist_object(target_type, object_id)
    if not obj:
        return JsonResponse({"error": "Checklist object not found."}, status=404)

    payload = _get_checklist_payload(obj)
    valid_item_ids = {item["template_item_id"] for item in payload["items"]}
    if template_item_id not in valid_item_ids:
        return JsonResponse(
            {"error": "Checklist item not configured for this object."}, status=400
        )

    desired_state = request.POST.get("is_completed") == "true"
    content_type = ContentType.objects.get_for_model(obj.__class__)
    state, _ = ChecklistItemState.objects.get_or_create(
        template_item_id=template_item_id,
        content_type=content_type,
        object_id=obj.id,
    )
    state.is_completed = desired_state
    if state.is_completed:
        state.completed_at = timezone.now()
        state.completed_by = request.user
    else:
        state.completed_at = None
        state.completed_by = None
    state.save(update_fields=["is_completed", "completed_at", "completed_by"])

    payload = _get_checklist_payload(obj)
    items = payload["items"]
    completed_count = sum(1 for item in items if item["is_completed"])
    return render(
        request,
        "inventory/partials/checklist_panel.html",
        {
            "target_type": target_type,
            "object_id": object_id,
            "items": items,
            "completed_count": completed_count,
            "total_count": len(items),
        },
    )


# def filled_form(request, serial_number):
#     shed = get_object_or_404(Shed, serial=serial_number)
#
#     # Load your background JPG
#     image_path = os.path.join("greenacres/inventory/T1-11 Build Sheet - Lantz_page-0001.jpg")
#     img = Image.open(image_path)
#     width, height = img.size  # Example: (2478, 3228)
#
#     buffer = BytesIO()
#     c = canvas.Canvas(buffer, pagesize=(width, height))
#
#     # Draw the scanned form as background
#     c.drawImage(ImageReader(image_path), 0, 0, width=width, height=height)
#
#     # Draw static values (this could be replaced with dynamic values from a form/model)
#     c.setFont("Helvetica", 50)
#
#     if shed.load:
#         c.drawString(1420, 3025, f"{shed.load.load_number}")
#
#     if shed.order_date:
#         c.drawString(1900, 3025, f"{format_dates(shed.order_date)}")
#
#     c.setFillColor(white)
#     c.rect(1802, 2922, 500, 75, 0, 1)
#     c.setFillColor(black)
#
#     if shed.pickup_date:
#         c.drawString(1175, 2930, f"{format_dates(shed.pickup_date)}")
#
#     c.drawString(1825, 2925, f"{shed.serial}")
#
#     # These will likely remain manual for now.
#     # c.drawString(1175, 2840, "Sales Person")
#     # c.drawString(1700, 2840, "Ordered By")
#     # c.drawString(2165, 2840, "Checked By")
#
#     c.drawString(1175, 2760, f"{shed.customer_code}")
#     c.drawString(1175, 2680, f"{shed.width}x{shed.length}")
#
#     # c.drawString(365, 2410, "12 in.") # Shed Wall Raise
#
#
#     # siding_x, siding_y = shed.siding_color
#     if shed.siding_color:
#         c.rect(*draw_color(shed.siding_color, 'siding'), 120, 70, 0, 1)
#
#     if shed.trim_color:
#         c.rect(*draw_color(shed.trim_color, 'trim'), 120, 70, 0, 1)
#
#     if shed.shutter_color:
#         c.rect(*draw_color(shed.shutter_color, 'shutters'), 120, 70, 0, 1)
#
#     if shed.door_color:
#         c.rect(*draw_color(shed.door_color, 'doors'), 120, 70, 0, 1)
#
#     c.rect(*draw_color(shed.trim_color, 'window_trim'), 120, 70, 0, 1)
#
#     c.save()
#     buffer.seek(0)
#
#     return FileResponse(buffer, content_type='application/pdf')


@login_required()
def filled_form(request, shed_id):
    shed = get_object_or_404(Shed, pk=shed_id)
    # Use the default BuildsheetLayout when one is available; fall back to
    # built-in hardcoded positions when no layout is configured.
    default_layout = (
        BuildsheetLayout.objects.filter(is_default=True).order_by("-updated_at").first()
    )
    buildsheet = Buildsheet(shed, layout=default_layout)
    pdf = buildsheet.generate()
    return FileResponse(
        pdf,
        as_attachment=False,
        filename=f"{shed.serial}.pdf",
        content_type="application/pdf",
    )


@login_required()
def shed_report(request):
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, "inventory/shed_report.html", context)


@login_required
def mark_shed_reviewed(request, shed_id):
    shed = get_object_or_404(Shed, pk=shed_id)

    if shed.reviewed_by_1 is None:
        shed.reviewed_by_1 = request.user
        shed.reviewed_at_1 = timezone.now()
        shed.save()
        messages.success(
            request, f"✅ First review recorded by {request.user.get_full_name()}."
        )
        return redirect("edit_shed", shed_id=shed_id)

    elif shed.reviewed_by_2 is None:
        if shed.reviewed_by_1 == request.user:
            messages.warning(
                request,
                "⚠️ You cannot complete the second review on your own shed entry.",
            )
        else:
            shed.reviewed_by_2 = request.user
            shed.reviewed_at_2 = timezone.now()
            shed.save()
            messages.success(
                request,
                f"✅ Second review completed by {request.user.get_full_name()}.",
            )
        return redirect("edit_shed", shed_id=shed_id)

    else:
        messages.info(request, "ℹ️ This shed has already been fully reviewed.")
        return redirect("edit_shed", shed_id=shed_id)


@login_required()
@require_POST
def receive_shed(request, shed_id):
    """
    Receive a shed that has arrived.
    Rule: GAGA -> Inventory; any other/blank code -> Sold.
    Currently treats ORDERED as receivable (easy to expand later).
    """
    from inventory.services.shed_transitions import receive_shed as svc_receive_shed

    shed = get_object_or_404(Shed, pk=shed_id)

    # Treat only ORDERED as receivable for now.
    if shed.status != Shed.Status.ORDERED:
        messages.info(
            request,
            f"{shed.serial} is already '{shed.get_status_display()}'; nothing to do.",
        )
        return redirect(request.META.get("HTTP_REFERER", "wishlist"))

    svc_receive_shed(shed, request.user)

    dest_status = shed.status
    messages.success(
        request,
        f"Received {shed.serial}: moved to {'Inventory' if dest_status == Shed.Status.INVENTORY else 'Sold Sheds'}.",
    )
    return redirect(request.META.get("HTTP_REFERER", "wishlist"))


@login_required()
@require_POST
def receive_load(request, load_id):
    """
    Receive an entire truck load at once.
    Marks the load as received and cascades to all ordered sheds in the load.
    Rule: GAGA -> Inventory; any other/blank code -> Sold (same as receive_shed).
    """
    from inventory.services.shed_transitions import receive_load as svc_receive_load

    load = get_object_or_404(TruckLoad, pk=load_id)

    # Check if load is already received
    if load.received_date:
        messages.info(
            request,
            f"Load {load} was already received on {load.received_date.strftime('%B %d, %Y')}.",
        )
        return redirect(request.META.get("HTTP_REFERER", "loads"))

    received_count, received_date_str = svc_receive_load(load, request.user)

    messages.success(
        request,
        f"Received Load {load} with {received_count} shed(s) on {received_date_str}.",
    )
    return redirect(request.META.get("HTTP_REFERER", "loads"))


# ============================================================================
# Shade Structure Views
# ============================================================================


@login_required
def add_shade_structure(request):
    """
    Create a new shade structure.
    Simpler than add_shed - no options formset needed.
    """
    if request.method == "POST":
        form = ShadeStructureForm(request.POST)
        if form.is_valid():
            structure = form.save()
            messages.success(
                request,
                f"You have successfully created shade structure {structure.serial}!",
            )
            return redirect("shade_structures")
    else:
        form = ShadeStructureForm()

    return render(
        request,
        "inventory/add_shade_structure.html",
        {
            "form": form,
            "title": "Add Shade Structure",
        },
    )


@management_required
def po_shipping_pdf_import(request):
    form = POShippingPdfImportForm(
        request.POST or None,
        request.FILES or None,
    )
    comparisons = None
    summary = {}

    if request.method == "POST" and form.is_valid():
        pdf_file = form.cleaned_data["pdf"]
        try:
            rows = extract_po_shipping_rows_from_pdf(pdf_file)
        except POShippingPdfParseError as exc:
            form.add_error("pdf", str(exc))
        else:
            updated_extra_items, updated_shed_links = record_received_po_quantities(
                rows, user=request.user
            )
            comparisons = compare_po_shipping_rows(rows)
            for comparison in comparisons:
                if comparison.status == "missing":
                    comparison.create_initial = _build_po_extra_load_item_initial(
                        comparison, request.user
                    )
                elif comparison.status == "shed_ready":
                    comparison.shed_link_payload = _sign_po_shed_link_payload(
                        comparison.row
                    )
                summary[comparison.status] = summary.get(comparison.status, 0) + 1

            if not rows:
                messages.warning(
                    request,
                    "No PO shipping rows were found in that PDF.",
                )
            elif updated_extra_items or updated_shed_links:
                messages.info(
                    request,
                    (
                        "Recorded received quantities for "
                        f"{updated_extra_items} extra load item(s) and "
                        f"{updated_shed_links} shed link(s)."
                    ),
                )
            summary["needs_review_total"] = summary.get(
                "date_mismatch", 0
            ) + summary.get("needs_review", 0)

    return render(
        request,
        "inventory/po_shipping_pdf_import.html",
        {
            "comparisons": comparisons,
            "form": form,
            "modal_create_form": ExtraLoadItemForm(
                initial={
                    "category": ExtraLoadItem.Category.FURNITURE,
                    "store": (
                        get_default_store(request.user).id
                        if get_default_store(request.user)
                        else None
                    ),
                }
            ),
            "summary": summary,
            "title": "PO Shipping PDF Import",
        },
    )


@management_required
@require_POST
def po_shed_link_create(request):
    try:
        payload = _load_po_shed_link_payload(request.POST.get("payload", ""))
    except ValueError as exc:
        return _po_shed_link_error(str(exc), status=400)

    shed = get_object_or_404(Shed, pk=request.POST.get("shed_id"))
    normalized_po_number = str(payload["normalized_po_number"])
    if normalize_po_number(shed.serial) != normalized_po_number:
        return _po_shed_link_error(
            "The selected shed does not match the LS PO number.",
            status=400,
        )

    existing_for_po = POShippingShedLink.objects.filter(
        normalized_po_number=normalized_po_number
    ).select_related("shed").first()
    existing_for_shed = POShippingShedLink.objects.filter(shed=shed).first()
    received_quantity = parse_snapshot_received_quantity(payload)
    if existing_for_po and existing_for_po.shed_id == shed.id:
        if received_quantity and (
            existing_for_po.received_quantity is None
            or received_quantity != existing_for_po.received_quantity
        ):
            existing_for_po.received_quantity = received_quantity
            existing_for_po.save(update_fields=["received_quantity", "updated_at"])
        return JsonResponse({"ok": True, "link": _po_shed_link_json(existing_for_po)})
    if existing_for_po:
        return _po_shed_link_error(
            f"PO {existing_for_po.po_number} is already linked to shed {existing_for_po.shed.serial}.",
            status=409,
        )
    if existing_for_shed and existing_for_shed.normalized_po_number != normalized_po_number:
        return _po_shed_link_error(
            f"Shed {shed.serial} is already linked to PO {existing_for_shed.po_number}.",
            status=409,
        )

    try:
        with transaction.atomic():
            link, _created = POShippingShedLink.objects.get_or_create(
                shed=shed,
                defaults={
                    "po_number": str(payload["po_number"]),
                    "normalized_po_number": normalized_po_number,
                    "shipping_date": parse_snapshot_shipping_date(payload),
                    "received_quantity": received_quantity,
                    "source_text": str(payload.get("source_text") or ""),
                    "parsed_lines": payload.get("lines") or [],
                    "created_by": request.user,
                },
            )
    except IntegrityError:
        return _po_shed_link_error(
            "That PO or shed was linked by another request. Refresh and review the current link.",
            status=409,
        )

    return JsonResponse({"ok": True, "link": _po_shed_link_json(link)})


@management_required
@require_POST
def po_extra_load_item_create(request):
    form = ExtraLoadItemForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {
                "ok": False,
                "errors": _form_error_messages(form),
            },
            status=400,
        )

    item = form.save()
    return JsonResponse(
        {
            "ok": True,
            "item": _extra_load_item_json(item),
        }
    )


@login_required
def add_extra_load_item(request):
    default_store = get_default_store(request.user)
    initial = {}

    load_id = (
        request.POST.get("load")
        if request.method == "POST"
        else request.GET.get("load")
    )
    if load_id:
        try:
            initial["load"] = int(load_id)
        except (TypeError, ValueError):
            pass

    if default_store is not None:
        initial["store"] = default_store

    if request.method != "POST":
        for field_name in (
            "name",
            "serial",
            "customer_code",
            "width",
            "length",
            "notes",
        ):
            value = request.GET.get(field_name)
            if value is not None:
                initial[field_name] = value

        category = request.GET.get("category")
        if category in ExtraLoadItem.Category.values:
            initial["category"] = category

    if request.method == "POST":
        form = ExtraLoadItemForm(request.POST)
        if form.is_valid():
            item = form.save()
            messages.success(
                request,
                f"You have successfully created extra load item {item.serial or item.name}!",
            )
            if item.load_id:
                return redirect("review_load", load_id=item.load_id)
            return redirect("loads")
    else:
        form = ExtraLoadItemForm(initial=initial)

    return render(
        request,
        "inventory/add_extra_load_item.html",
        {
            "cancel_url": (
                reverse("review_load", args=[initial.get("load")])
                if initial.get("load")
                else reverse("loads")
            ),
            "form": form,
            "title": "Add Extra Load Item",
        },
    )


@login_required
def edit_shade_structure(request, structure_id):
    """
    Edit an existing shade structure.
    Similar to edit_shed but simpler - no options to manage.
    """
    structure = get_object_or_404(ShadeStructure, pk=structure_id)

    if request.method == "POST":
        form = ShadeStructureForm(request.POST, instance=structure)
        if form.is_valid():
            form.save()
            messages.success(request, f"Shade structure {structure.serial} updated!")
            return redirect("shade_structures")
    else:
        form = ShadeStructureForm(instance=structure)

    return render(
        request,
        "inventory/edit_shade_structure.html",
        {
            "form": form,
            "structure": structure,
            "duplicate_serial_conflicts": annotate_duplicate_serial_conflicts(
                [structure]
            )[0].duplicate_serial_conflicts,
            "title": "Edit Shade Structure",
        },
    )


@login_required
@require_POST
def delete_shade_structure(request, structure_id):
    """
    Delete a shade structure with confirmation.
    Requires POST request to prevent accidental deletions.

    :param structure_id: ID of the shade structure to delete
    :param request: HTTP request
    :return: Redirect to shade structures list
    """
    structure = get_object_or_404(ShadeStructure, pk=structure_id)
    serial = structure.serial
    structure.delete()
    messages.success(request, f"You've deleted shade structure {serial}.")
    return redirect("shade_structures")


@login_required
def shade_structures(request):
    """
    List all shade structures.
    Similar to sold_sheds view but for shade structures.
    """
    context = {
        "structures": annotate_duplicate_serial_conflicts(
            ShadeStructure.objects.all().order_by("-order_date", "-serial")
        ),
        "title": "Shade Structures",
    }
    return render(request, "inventory/shade_structures.html", context=context)


# ---------------------------------------------------------------------------
# Buildsheet Layout Editor views
# ---------------------------------------------------------------------------


def _default_layout_data():
    """
    Return a copy of the built-in element coordinates as a JSON-serialisable dict
    using the new element-descriptor format:
    {name: {type, anchor, x, y, w, h, text}}.

    Legacy tuple elements in ``option_coords_painted`` are normalised automatically.
    """
    return Buildsheet.default_layout_elements()


def _normalise_layout_data(raw: dict) -> dict:
    """
    Ensure all entries in ``raw`` use the new element-descriptor format.
    Accepts both the legacy list format and the current dict format.
    """
    return {
        name: Buildsheet._normalise_named_element(name, elem)
        for name, elem in raw.items()
        if elem
    }


def _hydrate_layout_option_selections(elements: dict, shed_options) -> dict:
    """Expose legacy option mappings as direct selections in the editor."""
    option_ids_by_element = {}
    for option in shed_options:
        element_name = legacy_element_key_for_option(option)
        if element_name:
            option_ids_by_element.setdefault(element_name, []).append(option.pk)

    for name, elem in elements.items():
        if "shed_option_ids" not in elem and name in option_ids_by_element:
            elem["shed_option_ids"] = option_ids_by_element[name]
    return elements


def _validate_layout_option_selections(layout_data: dict) -> str | None:
    """Return a user-facing error for invalid direct option assignments."""
    option_elements = {}
    for element_name, elem in layout_data.items():
        option_ids = elem.get("shed_option_ids", [])
        if option_ids and elem.get("type") == "text":
            return "Text elements cannot be linked to shed options."
        for option_id in option_ids:
            option_elements.setdefault(option_id, []).append(element_name)

    duplicate_ids = {
        option_id
        for option_id, element_names in option_elements.items()
        if len(element_names) > 1
    }
    if duplicate_ids:
        duplicate_names = list(
            ShedOption.objects.filter(pk__in=duplicate_ids)
            .order_by("name")
            .values_list("name", flat=True)
        )
        return (
            "Each shed option can only be assigned to one layout element. "
            f"Remove the duplicate selection for: {', '.join(duplicate_names)}."
        )

    referenced_ids = set(option_elements)
    existing_ids = set(
        ShedOption.objects.filter(pk__in=referenced_ids).values_list("pk", flat=True)
    )
    if referenced_ids - existing_ids:
        return "One or more selected shed options no longer exist. Refresh and try again."
    return None


@login_required
def buildsheet_layout_list(request):
    """List all buildsheet layouts. Staff only."""
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to access this page.")
        return redirect("home")

    layouts = BuildsheetLayout.objects.select_related("created_by").all()
    return render(
        request,
        "inventory/buildsheet_layout_list.html",
        {"layouts": layouts, "title": "Buildsheet Layout Editor"},
    )


@login_required
@require_POST
def buildsheet_layout_create(request):
    """Create a new layout pre-populated with the default element positions. Staff only."""
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect("home")

    name = request.POST.get("name", "").strip() or "New Layout"
    description = request.POST.get("description", "").strip()
    is_default = request.POST.get("is_default") == "on"
    background_pdf = request.FILES.get("background_pdf")
    if background_pdf and not background_pdf.name.lower().endswith(".pdf"):
        messages.error(request, "Buildsheet template upload must be a PDF file.")
        return redirect("buildsheet_layout_list")

    layout_data = _default_layout_data()

    layout = BuildsheetLayout.objects.create(
        name=name,
        description=description,
        is_default=is_default,
        background_pdf=background_pdf,
        layout_data=layout_data,
        created_by=request.user,
    )

    BuildsheetLayoutAuditLog.objects.create(
        layout=layout,
        layout_name=layout.name,
        changed_by=request.user,
        action=BuildsheetLayoutAuditLog.Action.CREATE,
        previous_data={},
        new_data=layout_data,
        note="Created from default template.",
    )

    messages.success(request, f"Layout '{layout.name}' created.")
    return redirect("buildsheet_layout_editor", pk=layout.pk)


@login_required
def buildsheet_layout_editor(request, pk):
    """Drag-and-drop layout editor. Staff only."""
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to access this page.")
        return redirect("home")

    layout = get_object_or_404(BuildsheetLayout, pk=pk)
    audit_logs = layout.audit_logs.select_related("changed_by").order_by("-timestamp")[
        :20
    ]

    # Normalise saved data (handles both legacy list and new dict formats).
    # Start from the saved layout data (not merged with defaults) so that
    # deleted elements stay deleted and user-added elements are preserved.
    elements = _normalise_layout_data(layout.layout_data) if layout.layout_data else {}

    # If the layout has no elements at all, seed from defaults.
    if not elements:
        elements = _default_layout_data()

    shed_options = list(ShedOption.objects.order_by("name"))
    elements = _hydrate_layout_option_selections(elements, shed_options)

    # Build background URL for the editor canvas. Serve PDFs through a view that
    # permits same-origin framing; the global X-Frame-Options setting is DENY.
    pdf_url = (
        reverse("buildsheet_layout_pdf_preview", kwargs={"pk": layout.pk})
        if layout.background_pdf
        else None
    )
    if layout.background_image:
        bg_url = layout.background_image.url
    else:
        bg_url = None  # JS will fall back to the static default

    return render(
        request,
        "inventory/buildsheet_layout_editor.html",
        {
            "layout": layout,
            "elements": elements,
            "dynamic_text_fields": dynamic_text_editor_fields(),
            "shed_options": [
                {"id": option.pk, "name": option.name} for option in shed_options
            ],
            "audit_logs": audit_logs,
            "original_width": Buildsheet.ORIGINAL_WIDTH,
            "original_height": Buildsheet.ORIGINAL_HEIGHT,
            "target_width": Buildsheet.TARGET_WIDTH,
            "target_height": Buildsheet.TARGET_HEIGHT,
            "title": f"Edit Layout: {layout.name}",
            "bg_url": bg_url,
            "pdf_url": pdf_url,
            "dev_mode": request.GET.get("dev") == "1",
        },
    )


@login_required
@xframe_options_sameorigin
def buildsheet_layout_pdf_preview(request, pk):
    """Serve the layout PDF template for same-origin editor preview frames."""
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to access this page.")
        return redirect("home")

    layout = get_object_or_404(BuildsheetLayout, pk=pk)
    if not layout.background_pdf:
        raise Http404("No PDF template is configured for this layout.")

    response = FileResponse(
        layout.background_pdf.open("rb"),
        content_type="application/pdf",
    )
    response["Content-Disposition"] = (
        f'inline; filename="{layout.background_pdf.name.rsplit("/", 1)[-1]}"'
    )
    return response


@login_required
@require_POST
def buildsheet_layout_save(request, pk):
    """AJAX endpoint: persist updated element positions. Staff only."""
    if not request.user.is_staff:
        return JsonResponse({"error": "Permission denied"}, status=403)

    layout = get_object_or_404(BuildsheetLayout, pk=pk)

    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    new_layout_data = body.get("layout_data")
    if not isinstance(new_layout_data, dict):
        return JsonResponse({"error": "layout_data must be a JSON object"}, status=400)

    # Normalise to ensure consistent schema before storing
    new_layout_data = _normalise_layout_data(new_layout_data)
    for elem in new_layout_data.values():
        if elem.get("type") != "text":
            elem.setdefault("shed_option_ids", [])
    option_selection_error = _validate_layout_option_selections(new_layout_data)
    if option_selection_error:
        return JsonResponse({"error": option_selection_error}, status=400)

    note = str(body.get("note", ""))[:500]

    BuildsheetLayoutAuditLog.objects.create(
        layout=layout,
        layout_name=layout.name,
        changed_by=request.user,
        action=BuildsheetLayoutAuditLog.Action.UPDATE,
        previous_data=layout.layout_data,
        new_data=new_layout_data,
        note=note,
    )

    layout.layout_data = new_layout_data
    layout.save()

    return JsonResponse({"success": True, "message": "Layout saved successfully."})


@login_required
@require_POST
def buildsheet_layout_delete(request, pk):
    """Delete a layout. Staff only."""
    if not request.user.is_staff:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect("home")

    layout = get_object_or_404(BuildsheetLayout, pk=pk)

    # Log before deletion so the FK is still valid during log creation.
    BuildsheetLayoutAuditLog.objects.create(
        layout=layout,
        layout_name=layout.name,
        changed_by=request.user,
        action=BuildsheetLayoutAuditLog.Action.DELETE,
        previous_data=layout.layout_data,
        new_data={},
    )

    layout_name = layout.name
    layout.delete()

    messages.success(request, f"Layout '{layout_name}' deleted.")
    return redirect("buildsheet_layout_list")


# ---------------------------------------------------------------------------
# Floorplan editor views
# ---------------------------------------------------------------------------

# Canvas constraints used server-side for px_per_ft computation.
# The view is rotated so the long dimension (length) runs horizontally,
# hence the wider horizontal budget (900 px) vs. the shorter vertical one (640 px).
_FLOORPLAN_MAX_CANVAS_W = 900  # px  – horizontal (length direction)
_FLOORPLAN_MAX_CANVAS_H = 640  # px  – vertical   (width  direction)
_FLOORPLAN_MAX_PX_PER_FT = 40.0


def _floorplan_px_per_ft(width_ft: int, length_ft: int) -> float:
    """Return pixels-per-foot so the canvas fits within the max dimensions.

    The canvas is rendered in landscape orientation: length is horizontal and
    width is vertical, so length is constrained by MAX_CANVAS_W and width by
    MAX_CANVAS_H.
    """
    return min(
        _FLOORPLAN_MAX_CANVAS_W / max(length_ft, 1),
        _FLOORPLAN_MAX_CANVAS_H / max(width_ft, 1),
        _FLOORPLAN_MAX_PX_PER_FT,
    )


def _sync_floorplan_notifications(shed: Shed, user) -> None:
    """
    After saving a floorplan, create warning notifications for any locatable
    option that still has unplaced instances, and dismiss notifications whose
    options are now fully placed.

    Each assignment gets its own category key
    (``floorplan_unplaced_<assignment_pk>``) so lookups are exact and robust.
    """
    from notifications.models import Notification
    from notifications.services import NotificationService

    shed_ct = ContentType.objects.get_for_model(shed)

    # Placed count per assignment (single query)
    placed_counts: dict[int, int] = dict(
        FloorplanPlacement.objects.filter(shed=shed)
        .values("option_assignment_id")
        .annotate(cnt=Count("id"))
        .values_list("option_assignment_id", "cnt")
    )

    locatable_assignments = shed.option_links.filter(
        option__is_locatable=True
    ).select_related("option")

    for assignment in locatable_assignments:
        needed = assignment.quantity
        placed = placed_counts.get(assignment.pk, 0)
        option_name = assignment.option.name
        # One unique category per assignment – avoids fragile message __contains lookup
        assignment_category = f"floorplan_unplaced_{assignment.pk}"

        existing_qs = Notification.objects.filter(
            dismissed=False,
            category=assignment_category,
            content_type=shed_ct,
            object_id=shed.pk,
        )

        if placed < needed:
            still_needed = needed - placed
            msg = (
                f"Shed {shed.serial}: Option '{option_name}' still needs "
                f"{still_needed} placement(s) on the floorplan."
            )
            if not existing_qs.exists():
                NotificationService.create(
                    message=msg,
                    severity=Notification.Severity.WARNING,
                    category=assignment_category,
                    context_object=shed,
                )
        else:
            # Fully placed – dismiss any open warnings for this assignment
            existing_qs.update(dismissed=True, dismissed_at=timezone.now())


@login_required
def floorplan_editor(request, shed_id: int):
    """Render the per-shed drag-and-drop floorplan editor."""
    shed = get_object_or_404(Shed, pk=shed_id)

    try:
        shed_w = int(shed.width)
        shed_l = int(shed.length)
    except (ValueError, TypeError):
        messages.error(request, "Shed has invalid dimensions for floorplan editor.")
        return redirect("home")

    px = _floorplan_px_per_ft(shed_w, shed_l)
    # Canvas is landscape: length runs horizontally, width runs vertically.
    canvas_w = round(shed_l * px)
    canvas_h = round(shed_w * px)

    # Locatable options for this shed with current placements.
    # Window box is purely decorative and does not require a floorplan position.
    locatable_assignments = (
        shed.option_links.filter(option__is_locatable=True)
        .exclude(option__name__icontains="window box")
        .select_related("option")
        .prefetch_related("floorplan_placements")
        .order_by("option__name")
    )

    options_data = []
    for assignment in locatable_assignments:
        existing = list(
            assignment.floorplan_placements.order_by("placement_index").values(
                "placement_index", "pos_x", "pos_y", "wall"
            )
        )
        options_data.append(
            {
                "assignment_id": assignment.pk,
                "option_id": assignment.option.pk,
                "name": assignment.option.name,
                "quantity": assignment.quantity,
                "width_ft": float(assignment.option.floorplan_width_ft or 3.0),
                "depth_ft": float(assignment.option.floorplan_depth_ft or 0.5),
                "placed_count": len(existing),
                "placements": existing,
            }
        )

    return render(
        request,
        "inventory/floorplan_editor.html",
        {
            "shed": shed,
            "shed_width_ft": shed_w,
            "shed_length_ft": shed_l,
            "px_per_ft": round(px, 4),
            "canvas_w": canvas_w,
            "canvas_h": canvas_h,
            "options_json": json.dumps(options_data),
            "title": f"Floorplan: {shed.serial}",
        },
    )


@login_required
@require_POST
def floorplan_save(request, shed_id: int):
    """AJAX: atomically replace all placements for a shed and sync notifications."""
    shed = get_object_or_404(Shed, pk=shed_id)

    try:
        body = json.loads(request.body)
    except (ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    placements_data = body.get("placements")
    if not isinstance(placements_data, list):
        return JsonResponse({"error": "'placements' must be a JSON array."}, status=400)

    errors: list[str] = []
    new_placements: list[FloorplanPlacement] = []

    for i, p in enumerate(placements_data):
        try:
            assignment = ShedOptionAssignment.objects.select_related("option").get(
                pk=int(p["assignment_id"]), shed=shed
            )
            new_placements.append(
                FloorplanPlacement(
                    shed=shed,
                    option_assignment=assignment,
                    placement_index=int(p.get("placement_index", 1)),
                    pos_x=float(p["pos_x"]),
                    pos_y=float(p["pos_y"]),
                    wall=str(p.get("wall", "")),
                    placed_by=request.user,
                )
            )
        except (
            ShedOptionAssignment.DoesNotExist,
            KeyError,
            ValueError,
            TypeError,
        ) as exc:
            logger.warning("Floorplan save validation error for entry %d: %s", i, exc)
            errors.append(f"Entry {i}: invalid placement data")

    if errors:
        return JsonResponse(
            {"error": "Validation failed.", "details": errors}, status=400
        )

    with transaction.atomic():
        FloorplanPlacement.objects.filter(shed=shed).delete()
        FloorplanPlacement.objects.bulk_create(new_placements)

    _sync_floorplan_notifications(shed, request.user)

    # Compute unplaced count in 2 queries instead of N+1
    placed_counts_after: dict[int, int] = dict(
        FloorplanPlacement.objects.filter(shed=shed)
        .values("option_assignment_id")
        .annotate(cnt=Count("id"))
        .values_list("option_assignment_id", "cnt")
    )
    unplaced = sum(
        1
        for o in shed.option_links.filter(option__is_locatable=True)
        if placed_counts_after.get(o.pk, 0) < o.quantity
    )

    return JsonResponse(
        {
            "success": True,
            "message": "Floorplan saved.",
            "unplaced_count": unplaced,
        }
    )
