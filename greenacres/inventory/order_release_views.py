"""Release a load's packet, and order from it. Two separate buttons (#686)."""

import hashlib
import json
import logging

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)
from inventory.models import LoadRelease, TruckLoad
from inventory.notification_events import LOAD_ORDER
from inventory.order_views import can_note_load
from inventory.services.order_release import (
    MAYBE_SENT,
    PacketMissing,
    can_retry,
    contents_fingerprint,
    copy_history,
    differences,
    load_contents,
    load_label,
    next_revision,
    open_problems,
    order_by_builder,
    order_data,
    order_history,
    order_message,
    order_release,
    order_rule,
    ordered_baseline,
    packet_bytes,
    release_load,
    retry_copy,
    shop_group,
    uses_loading_brief,
)
from notifications.compose import (
    ComposeError,
    enabled_templates,
    fingerprint,
    panel,
    parse_one_offs,
)
from notifications.dispatch import dedupe_addresses

logger = logging.getLogger(__name__)


class ReleaseForm(forms.Form):
    order_date = forms.DateField(
        label="Order date to print",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    shop_note = forms.CharField(
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    reason = forms.CharField(max_length=500, required=False)

    def __init__(self, *args, replaces=False, needs_reason=False, **kwargs):
        super().__init__(*args, **kwargs)
        note, reason = self.fields["shop_note"], self.fields["reason"]
        note.label = "What changed" if replaces else "Note to the shop (optional)"
        note.help_text = "Printed on the cover page and included in the email."
        note.required = replaces
        reason.label = "Why it's all right to release with these open"
        reason.required = needs_reason
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


def _token(*parts):
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def _seen(release, templates):
    """What the send page showed: people, wording, the packet and the trailer plan."""
    from delivery.services.loading_brief import plan_state

    plan_key = plan_state(release.load)[1] if uses_loading_brief(templates) else ""
    return fingerprint(templates, order_data(release), release.sha256, plan_key)


def _builder_context(release, templates):
    """The order step when a built email is turned on."""
    from delivery.services.loading_brief import plan_state, saved_pictures

    if not templates:
        return {}
    context = {"built": True, "copies": []}
    copies = list(copy_history(release.load)[:20]) if release else []
    for item in copies:
        item.can_retry = can_retry(item) and f":{release.pk}:" in item.event_key
        item.retried = any(
            other.event_key.endswith(f":retry-{item.pk}") for other in copies
        )
    context["copies"] = copies
    if release is None:
        return context
    data = panel(templates, order_data(release))
    shop = shop_group([item["group"] for item in data["groups"]])
    context |= {
        "panel": data,
        "shop_ready": shop is not None,
        "seen": _seen(release, templates),
    }
    if uses_loading_brief(templates):
        key = plan_state(release.load)[1]
        context["draw_pictures"] = saved_pictures(release.load, key) is None
    return context


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def load_release(request, load_id):
    if not can_note_load(request.user):
        raise PermissionDenied
    load = get_object_or_404(TruckLoad, pk=load_id)
    contents = load_contents(load)
    problems = open_problems(load)
    unexplained = [item for item in problems if not item["note"]]
    releases = list(load.releases.select_related("released_by", "ordered_by"))
    current = releases[0] if releases else None
    baseline = ordered_baseline(load)
    replaces = next_revision(load, baseline) > 0
    token = _token(
        contents_fingerprint(contents), unexplained, current and current.pk, replaces
    )
    options = {"replaces": replaces, "needs_reason": bool(unexplained)}
    form = ReleaseForm(initial={"order_date": timezone.localdate()}, **options)
    problem, status = "", 200

    if request.method == "POST":
        form = ReleaseForm(request.POST, **options)
        status = 422
        if not contents:
            problem = "There are no sheds on this load."
        elif request.POST.get("token") != token:
            status = 409
            problem = (
                "The load or its open problems changed after you opened this page. "
                "Nothing was released. Check the updated list."
            )
        elif form.is_valid():
            try:
                release = release_load(
                    load, user=request.user, problems=problems, **form.cleaned_data
                )
            except ValueError as error:
                problem = str(error)
            except Exception:  # shown to staff; nothing was saved or sent
                logger.exception("Load %s packet could not be made", load.pk)
                problem = (
                    "The packet could not be made, so nothing was released. Open each "
                    "buildsheet to find the one that fails."
                )
            else:
                messages.success(
                    request,
                    f"Packet released: {release.pages} pages. Nothing was sent and "
                    "nothing was marked ordered.",
                )
                return redirect("load_release", load_id=load.pk)
        else:
            problem = "Check the highlighted fields."

    changed = bool(current and current.fingerprint != contents_fingerprint(contents))
    status_by_shed, removed = differences(current.contents if current else [], contents)
    rule = order_rule()
    always = rule.recipients() if rule else []
    optional = rule.optional_recipients() if rule else []
    history = list(order_history(load)[:20])
    return render(
        request,
        "inventory/load_release.html",
        {
            "load": load,
            "label": load_label(load),
            "contents": contents,
            "problems": problems,
            "unexplained": unexplained,
            "form": form,
            "token": token,
            "problem": problem,
            "replaces": replaces,
            "current": current,
            "releases": releases,
            **_builder_context(
                None if changed else current, enabled_templates(LOAD_ORDER)
            ),
            "changed": changed,
            "changes": [
                f"{row['serial']} ({status_by_shed[row['shed_id']].lower()})"
                for row in contents
                if status_by_shed[row["shed_id"]] != "Same"
            ]
            + [f"{serial} (taken off)" for serial in removed],
            "message": order_message(current, attach=False) if current else None,
            "always": always,
            "optional": optional,
            "email_on": bool(rule and rule.enabled),
            "history": history,
            "latest_id": history[0].pk if history else 0,
            "maybe_sent": any(item.status in MAYBE_SENT for item in history),
            "wrong_date": current
            and not current.ordered_at
            and current.order_date != timezone.localdate(),
            "manufacturers": sorted(
                {
                    shed.manufacturer.name
                    for shed in load.shed_set.select_related("manufacturer")
                    if shed.manufacturer
                }
            ),
        },
        status=status,
    )


@login_required
@require_POST
def load_order(request, pk):
    """The one button: email the released packet and mark the load ordered."""
    if not can_note_load(request.user):
        raise PermissionDenied
    release = get_object_or_404(LoadRelease.objects.select_related("load"), pk=pk)
    load = release.load
    back = redirect("load_release", load_id=load.pk)
    templates = enabled_templates(LOAD_ORDER)
    rule = order_rule()
    optional = rule.optional_recipients() if rule else []
    chosen = dedupe_addresses(request.POST.getlist("optional"))
    history = order_history(load)
    latest = history.first()
    again = load.ordered or history.filter(status__in=MAYBE_SENT).exists()

    def refuse(text):
        messages.error(request, f"{text} Nothing was sent.")
        return back

    if load.releases.first() != release:
        return refuse("There is a newer release for this load.")
    if release.fingerprint != contents_fingerprint(load_contents(load)):
        return refuse(
            "The load changed after this packet was released. Release it again."
        )
    if request.POST.get("after_delivery") != str(latest.pk if latest else 0):
        return refuse("Someone else may have just sent this. Check the history.")
    if again and request.POST.get("again") != "yes":
        return refuse("Confirm that you want to send this load again.")
    if templates:
        return _order_with_builder(request, release, templates, latest, refuse, back)
    if rule is None or not rule.enabled:
        return refuse("This email is turned off.")
    allowed = {address.lower() for address in optional}
    if any(address.lower() not in allowed for address in chosen):
        return refuse("Choose optional recipients from the list shown.")
    if not rule.recipients() and not chosen:
        return refuse("Choose at least one recipient.")
    try:
        result = order_release(
            release,
            user=request.user,
            rule=rule,
            optional=chosen,
            after_delivery=latest.pk if latest else 0,
        )
    except PacketMissing:
        return refuse("The saved packet is missing or damaged. Release it again.")
    if result.accepted:
        messages.success(
            request,
            f"Ordered. The packet went to {', '.join(result.targets)} and the load is "
            "marked ordered.",
        )
    elif result.duplicate:
        messages.warning(
            request, "That order was already handled. It was not sent twice."
        )
    else:
        messages.error(request, f"The load was not marked ordered. {result.message}")
    return back


def _order_with_builder(request, release, templates, latest, refuse, back):
    if request.POST.get("seen") != _seen(release, templates):
        return refuse(
            "The people, wording or trailer plan changed after you opened this page. "
            "Check it again."
        )
    try:
        results = order_by_builder(
            release,
            templates,
            user=request.user,
            after_delivery=latest.pk if latest else 0,
            skip=request.POST.getlist("skip"),
            one_offs=parse_one_offs(request.POST),
        )
    except PacketMissing:
        return refuse("The saved packet is missing or damaged. Release it again.")
    except ComposeError as error:
        return refuse(str(error))
    except Exception:  # raised only before the first email
        logger.exception("Order emails for release %s could not be made", release.pk)
        return refuse("The emails could not be made.")
    shop, copies = results[0], results[1:]
    if shop.duplicate:
        messages.warning(
            request, "That order was already handled. It was not sent twice."
        )
        return back
    if not shop.accepted:
        messages.error(
            request,
            f"The load was not marked ordered, and no other emails went out. {shop.message}",
        )
        return back
    reached = dedupe_addresses(
        address for item in results if item.accepted for address in item.targets
    )
    messages.success(
        request, f"Ordered. Sent to {', '.join(reached)}. The load is marked ordered."
    )
    for item in copies:
        if not item.accepted:
            messages.warning(
                request,
                f"The shop has the order, but the email to {', '.join(item.targets)} "
                f"did not go through. You can send it again below. {item.message}",
            )
    return back


@login_required
@require_POST
def load_order_retry(request, pk, delivery_id):
    """Send one failed copy of an order again. The shop is not emailed."""
    if not can_note_load(request.user):
        raise PermissionDenied
    release = get_object_or_404(LoadRelease.objects.select_related("load"), pk=pk)
    delivery = get_object_or_404(
        copy_history(release.load),
        pk=delivery_id,
        event_key__startswith=f"load_order:{release.load_id}:{release.pk}:",
    )
    problem = ""
    if release.load.releases.first() != release:
        problem = "There is a newer release for this load."
    elif release.fingerprint != contents_fingerprint(load_contents(release.load)):
        problem = "The load changed after this packet was released. Release it again."
    if problem:
        messages.error(request, f"{problem} Nothing was sent.")
        return redirect("load_release", load_id=release.load_id)
    if not can_retry(delivery):
        messages.warning(request, "That email already went out.")
        return redirect("load_release", load_id=release.load_id)
    try:
        result = retry_copy(
            release, enabled_templates(LOAD_ORDER), delivery, user=request.user
        )
    except PacketMissing:
        messages.error(request, "The saved packet is missing. Nothing was sent.")
    except ComposeError as error:
        messages.error(request, f"{error} Nothing was sent.")
    else:
        if result.accepted:
            messages.success(request, f"Sent to {', '.join(result.targets)}.")
        elif result.duplicate:
            messages.warning(request, "That was already sent again.")
        else:
            messages.error(request, result.message)
    return redirect("load_release", load_id=release.load_id)


@login_required
@require_GET
def load_release_pdf(request, pk):
    release = get_object_or_404(LoadRelease.objects.select_related("load"), pk=pk)
    try:
        data = packet_bytes(release)
    except PacketMissing:
        messages.error(request, "That saved packet is missing or damaged.")
        return redirect("load_order_readiness", load_id=release.load_id)
    suffix = f" revision {release.revision}" if release.revision else ""
    response = HttpResponse(data, content_type="application/pdf")
    name = f"{load_label(release.load)} buildsheets{suffix}.pdf"
    response["Content-Disposition"] = f'inline; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    return response
