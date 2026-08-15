from collections import defaultdict

from django.contrib.contenttypes.models import ContentType

from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistVariant,
    Shed,
)

PHOTO_CHECKLIST_LABELS = {"photos - take", "photos - upload"}


def annotate_shed_checklist_summaries(sheds):
    """
    Attach read-only checklist summaries to shed objects for list rendering.

    The interactive checklist payload creates missing state rows; list views should
    only report the current state while users are scanning inventory.
    """
    sheds = list(sheds)
    real_sheds = [shed for shed in sheds if isinstance(shed, Shed) and shed.id]
    if not real_sheds:
        return sheds

    content_type = ContentType.objects.get_for_model(Shed)
    shed_ids = [shed.id for shed in real_sheds]
    assigned_templates = defaultdict(list)
    assignments = (
        ChecklistTemplateAssignment.objects.filter(
            content_type=content_type,
            object_id__in=shed_ids,
            template__is_active=True,
        )
        .select_related("template")
        .prefetch_related("template__items")
        .order_by("template__name")
    )
    for assignment in assignments:
        assigned_templates[assignment.object_id].append(assignment.template)

    fallback_keys = set()
    for shed in real_sheds:
        if assigned_templates.get(shed.id):
            continue
        fallback_keys.add((shed.style, _default_shed_checklist_type(shed)))

    fallback_templates = {}
    if fallback_keys:
        templates = (
            ChecklistTemplate.objects.filter(
                target_type=ChecklistTemplate.TargetType.SHED,
                is_active=True,
                category_key__in={key[0] for key in fallback_keys},
                checklist_type__in={key[1] for key in fallback_keys},
            )
            .prefetch_related("items")
            .order_by("name")
        )
        for template in templates:
            key = (template.category_key, template.checklist_type)
            fallback_templates.setdefault(key, template)

    template_items_by_shed = {}
    all_item_ids = set()
    for shed in real_sheds:
        templates = assigned_templates.get(shed.id)
        if not templates:
            template = fallback_templates.get(
                (shed.style, _default_shed_checklist_type(shed))
            )
            templates = [template] if template else []

        items = []
        for template in templates:
            items.extend(list(template.items.all()))
        template_items_by_shed[shed.id] = (templates, items)
        all_item_ids.update(item.id for item in items)

    states = {}
    if all_item_ids:
        states = {
            (state.object_id, state.template_item_id): state
            for state in ChecklistItemState.objects.filter(
                content_type=content_type,
                object_id__in=shed_ids,
                template_item_id__in=all_item_ids,
            )
        }

    for shed in real_sheds:
        templates, items = template_items_by_shed.get(shed.id, ([], []))
        checklist_items = []
        for item in items:
            state = states.get((shed.id, item.id))
            checklist_items.append(
                {
                    "label": item.label,
                    "is_completed": bool(state and state.is_completed),
                    "is_photo_step": item.label.strip().lower()
                    in PHOTO_CHECKLIST_LABELS,
                }
            )

        completed_count = sum(1 for item in checklist_items if item["is_completed"])
        shed.checklist_summary = {
            "template_names": [template.name for template in templates],
            "items": checklist_items,
            "photo_items": [
                item for item in checklist_items if item["is_photo_step"]
            ],
            "completed_count": completed_count,
            "open_count": len(checklist_items) - completed_count,
            "total_count": len(checklist_items),
        }

    return sheds


def _default_shed_checklist_type(shed):
    if shed.customer_code == "GAGA":
        return ChecklistVariant.STOCK_SHED
    if shed.is_kit:
        return ChecklistVariant.BUILD_ON_SITE
    return (
        getattr(shed, "checklist_type", ChecklistVariant.ORDERED_SHED)
        or ChecklistVariant.ORDERED_SHED
    )
