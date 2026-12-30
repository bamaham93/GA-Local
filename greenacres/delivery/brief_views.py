"""Preview and send a load's Loading Brief."""

import logging

from delivery.models import LoadingBriefSettings
from delivery.services.load_pictures import BadPicture, StalePlan, accept_pictures
from delivery.services.loading_brief import (
    LOADING_BRIEF,
    MAYBE_SENT,
    PICTURES,
    brief_history,
    brief_status,
    driver_person,
    latest_brief_id,
    load_label,
    plan_state,
    save_pictures,
    saved_pictures,
    send_brief,
)
from delivery.views import can_manage_load
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from inventory.models import TruckLoad
from notifications.compose import (
    ComposeError,
    enabled_templates,
    fingerprint,
    panel,
    parse_one_offs,
)

logger = logging.getLogger(__name__)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def loading_brief(request, load_id):
    if not can_manage_load(request.user):
        raise PermissionDenied
    load = get_object_or_404(
        TruckLoad.objects.select_related("driver__person"), pk=load_id
    )
    templates = enabled_templates(LOADING_BRIEF)
    data, key = {"load": load}, plan_state(load)[1]
    latest = latest_brief_id(load)
    history = list(brief_history(load)[:20])
    maybe_sent = any(item.status in MAYBE_SENT for item in history)
    seen = fingerprint(templates, data, key)

    if request.method == "POST":
        problem = ""
        if request.POST.get("seen") != seen:
            problem = (
                "The load, the people or the wording changed after you opened this "
                "page. Check it again."
            )
        elif request.POST.get("after") != str(latest):
            problem = "Someone else may have just sent this. Check the history."
        elif maybe_sent and request.POST.get("again") != "yes":
            problem = "Confirm that you want to send it again."
        else:
            try:
                results = send_brief(
                    load,
                    actor=request.user,
                    after=latest,
                    skip=request.POST.getlist("skip"),
                    one_offs=parse_one_offs(request.POST),
                )
            except ComposeError as error:
                problem = str(error)
            except Exception:  # raised only before the first email
                logger.exception("Loading Brief for load %s could not be made", load.pk)
                problem = "The email could not be made."
            else:
                for result in results:
                    if result.accepted:
                        text = f"Sent to {', '.join(result.targets)}."
                        messages.success(request, text)
                    elif result.duplicate:
                        messages.warning(request, "That was already sent.")
                    else:
                        messages.error(request, result.message)
        if problem:
            messages.error(request, f"{problem} Nothing was sent.")
        return redirect("loading_brief", load_id=load.pk)

    person = driver_person(load)
    return render(
        request,
        "delivery/loading_brief.html",
        {
            "load": load,
            "label": load_label(load),
            "person": person,
            "status": brief_status(load, key),
            "panel": panel(templates, data) if templates else None,
            "seen": seen,
            "latest": latest,
            "history": history,
            "maybe_sent": maybe_sent,
            "draw_pictures": saved_pictures(load, key) is None,
            "brief_settings": LoadingBriefSettings.current(),
        },
    )


@login_required
@require_POST
def save_brief_pictures(request, load_id):
    """Keep the browser's drawing of this plan for the next Loading Brief."""
    if not can_manage_load(request.user):
        raise PermissionDenied
    load = get_object_or_404(TruckLoad, pk=load_id)
    key = plan_state(load)[1]
    try:
        pictures = accept_pictures(load, request.POST, PICTURES, key=key)
    except StalePlan:
        return JsonResponse({"saved": False, "changed": True}, status=409)
    except BadPicture:
        return JsonResponse({"saved": False}, status=422)
    save_pictures(load, key, pictures)
    return JsonResponse({"saved": True})
