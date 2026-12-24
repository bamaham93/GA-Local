"""Preview and send the load-ordered email (issue #651)."""

import base64
import logging

from delivery.services.load_ordered_email import (
    load_email_history,
    load_ordered_rule,
    message_fingerprint,
    preview_html,
    render_load_ordered_message,
    send_load_ordered_email,
)
from delivery.services.load_pictures import (
    BadPicture,
    StalePlan,
    accept_pictures,
    load_drawing,
    sign_picture,
    signed_picture,
)
from delivery.views import can_manage_load
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from inventory.models import NotificationDelivery, TruckLoad
from notifications.dispatch import dedupe_addresses

logger = logging.getLogger(__name__)
Status = NotificationDelivery.Status
CHANGED = (
    "The load, its layout or the recipients changed after you opened the "
    "preview. Nothing was sent. This is the updated preview."
)


def _preview_picture(request, load):
    """The browser's picture of this plan: (picture, plan key, note for staff)."""
    if request.method != "POST" or not request.POST.get("picture"):
        return None, "", ""
    try:
        key = load_drawing(load)["key"]
        if request.POST.get("step") == "preview":
            posted = accept_pictures(load, request.POST, ("picture",), key=key)
            return posted["picture"], key, ""
        signature = request.POST.get("picture_signature", "")
        return (
            signed_picture(load, key, request.POST["picture"], signature),
            key,
            "",
        )
    except StalePlan:
        return None, "", CHANGED
    except BadPicture:
        return None, "", "The shed picture could not be used, so this is the schematic."


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def load_ordered_email(request, load_id):
    if not can_manage_load(request.user):
        raise PermissionDenied
    load = get_object_or_404(TruckLoad, pk=load_id)
    if not load.ordered:
        messages.error(request, "Mark this load ordered before sending its email.")
        return redirect("review_load", load_id=load.pk)

    rule = load_ordered_rule()
    always = rule.recipients() if rule else []
    optional = rule.optional_recipients() if rule else []
    chosen = dedupe_addresses(request.POST.getlist("optional"))
    problem = ""
    message = None
    previewing = request.method == "POST" and request.POST.get("step") == "preview"
    picture, picture_key, picture_note = _preview_picture(request, load)
    try:
        message = render_load_ordered_message(load, picture=picture)
    except Exception:  # shown to staff; nothing can be sent without the picture
        logger.exception("Load %s email preview failed", load.pk)
        problem = (
            "The trailer picture or email could not be created, so nothing can be "
            "sent. Check the load's dimensions and try again."
        )
    if not problem and (rule is None or not rule.enabled):
        problem = "This email is turned off. An administrator can turn it on under Notification rules."
    elif not problem and not always and not optional:
        problem = (
            "No recipients are set up. An administrator can add them to the "
            "load-ordered recipient lists."
        )

    history = list(load_email_history(load)[:20])
    latest_id = history[0].pk if history else 0
    fingerprint = message_fingerprint(message, always, optional) if message else ""
    # Anything that may have reached people needs a deliberate second yes.
    maybe_sent = [
        item
        for item in history
        if item.status in (Status.SENT, Status.SENDING, Status.UNCERTAIN)
    ]
    status_code = 200

    if previewing:
        # Only the picture was added. The reason for a rejected send stays on screen.
        if not problem and (picture_note or request.POST.get("changed")):
            problem = picture_note or CHANGED
    elif request.method == "POST":
        status_code = 409
        allowed = {address.lower() for address in optional}
        if problem:
            pass
        elif any(address.lower() not in allowed for address in chosen):
            problem = "Choose optional recipients from the list shown."
            chosen = [address for address in chosen if address.lower() in allowed]
        elif not always and not chosen:
            problem = "Choose at least one recipient."
        elif request.POST.get("after_delivery") != str(latest_id):
            problem = (
                "This load's email history changed after you opened the preview. "
                "It was not sent again. Review the history below."
            )
        elif request.POST.get("fingerprint") != fingerprint:
            problem = CHANGED
        elif maybe_sent and request.POST.get("resend") != "yes":
            problem = "Confirm that you want to send this email again."
        else:
            result = send_load_ordered_email(
                load,
                user=request.user,
                rule=rule,
                message=message,
                optional=chosen,
                after_delivery=latest_id,
            )
            if result.accepted:
                messages.success(
                    request,
                    f"Load-ordered email accepted for {', '.join(result.targets)}.",
                )
                return redirect("review_load", load_id=load.pk)
            if result.duplicate:
                messages.warning(
                    request, "That email was already handled. It was not sent twice."
                )
            else:
                messages.error(
                    request,
                    f"The load is still ordered, but its email was not confirmed: {result.message}",
                )
            return redirect("load_ordered_email", load_id=load.pk)

    return render(
        request,
        "delivery/load_ordered_email.html",
        {
            "load": load,
            "message": message,
            "preview": preview_html(message) if message else "",
            "problem": problem,
            "can_send": bool(
                message and rule and rule.enabled and (always or optional)
            ),
            "always": always,
            "optional": optional,
            "chosen": {address.lower() for address in chosen},
            "history": history,
            "maybe_sent": bool(maybe_sent),
            "latest_id": latest_id,
            "fingerprint": fingerprint,
            "picture": base64.b64encode(picture).decode() if picture else "",
            "picture_signature": (
                sign_picture(load, picture_key, picture) if picture else ""
            ),
            # Ask the browser to draw the sheds, once per visit.
            "draw_picture": bool(message and not picture and not previewing),
            "changed": problem == CHANGED,
        },
        status=status_code,
    )
