import urllib.parse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from inventory.models import Shed

from .forms import LotMoveTaskForm, WorkerActionForm
from .models import LotMoveTask


@login_required
def move_request_list(request):
    """List open, assigned, in-progress, and needs-review lot move requests."""
    tasks = (
        LotMoveTask.objects.filter(
            status__in=[
                LotMoveTask.Status.OPEN,
                LotMoveTask.Status.ASSIGNED,
                LotMoveTask.Status.IN_PROGRESS,
                LotMoveTask.Status.NEEDS_REVIEW,
            ]
        )
        .select_related("shed", "from_zone", "to_zone", "requested_by", "assigned_to")
        .order_by("priority", "-requested_at")
    )
    return render(
        request,
        "lot/move_request_list.html",
        {"title": "Lot Move Requests", "tasks": tasks},
    )


@login_required
def move_request_history(request):
    """List completed, blocked, and cancelled lot move requests."""
    tasks = (
        LotMoveTask.objects.filter(
            status__in=[
                LotMoveTask.Status.COMPLETED,
                LotMoveTask.Status.BLOCKED,
                LotMoveTask.Status.CANCELLED,
            ]
        )
        .select_related(
            "shed",
            "from_zone",
            "to_zone",
            "requested_by",
            "assigned_to",
            "completed_by",
        )
        .order_by("-requested_at")
    )
    return render(
        request,
        "lot/move_request_history.html",
        {"title": "Move Request History", "tasks": tasks},
    )


@login_required
def move_request_create(request):
    """Create a new lot move request."""
    initial = {}
    shed_id = request.GET.get("shed")
    if shed_id:
        shed = Shed.objects.filter(pk=shed_id).first()
        if shed:
            initial["shed"] = shed
            if shed.current_lot_zone_id:
                initial["from_zone"] = shed.current_lot_zone_id

    if request.method == "POST":
        form = LotMoveTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.requested_by = request.user
            if task.assigned_to:
                task.status = LotMoveTask.Status.ASSIGNED
            task.save()
            messages.success(
                request,
                f"Move request created for shed {task.shed.serial}.",
            )
            return redirect("lot:move_request_detail", pk=task.pk)
    else:
        form = LotMoveTaskForm(initial=initial)

    return render(
        request,
        "lot/move_request_create.html",
        {"title": "Create Move Request", "form": form},
    )


@login_required
def move_request_detail(request, pk):
    """View and act on a lot move request."""
    task = get_object_or_404(
        LotMoveTask.objects.select_related(
            "shed",
            "from_zone",
            "to_zone",
            "requested_by",
            "assigned_to",
            "completed_by",
        ),
        pk=pk,
    )
    shed = task.shed

    action_form = WorkerActionForm()

    if request.method == "POST":
        action_form = WorkerActionForm(request.POST)
        if action_form.is_valid():
            action = action_form.cleaned_data["action"]
            worker_notes = action_form.cleaned_data.get("worker_notes", "").strip()

            if worker_notes:
                task.worker_notes = (
                    f"{task.worker_notes}\n\n{worker_notes}".strip()
                    if task.worker_notes
                    else worker_notes
                )

            if action == "start":
                task.status = LotMoveTask.Status.IN_PROGRESS
                task.started_at = timezone.now()
                if not task.assigned_to:
                    task.assigned_to = request.user
                task.save()

            elif action == "complete":
                task.status = LotMoveTask.Status.COMPLETED
                task.completed_at = timezone.now()
                task.completed_by = request.user
                shed.current_lot_zone = task.to_zone
                with transaction.atomic():
                    shed.save(update_fields=["current_lot_zone"])
                    task.save()

            elif action == "block":
                task.status = LotMoveTask.Status.BLOCKED
                task.save()

            elif action == "cancel":
                task.status = LotMoveTask.Status.CANCELLED
                task.save()
            messages.success(
                request,
                f"Move request marked as {task.get_status_display()}.",
            )
            return redirect("lot:move_request_detail", pk=task.pk)

    # Build Gmail compose URL
    gmail_url = _build_gmail_url(request, task)

    # Shed move history for this shed
    shed_history = (
        LotMoveTask.objects.filter(shed=shed)
        .exclude(pk=task.pk)
        .select_related("from_zone", "to_zone", "requested_by", "completed_by")
        .order_by("-requested_at")[:10]
    )

    return render(
        request,
        "lot/move_request_detail.html",
        {
            "title": f"Move Request #{task.pk}",
            "task": task,
            "shed": shed,
            "action_form": action_form,
            "gmail_url": gmail_url,
            "shed_history": shed_history,
        },
    )


@login_required
def shed_move_history(request, shed_id):
    """Show the move history for a specific shed."""
    shed = get_object_or_404(Shed, pk=shed_id)
    tasks = (
        LotMoveTask.objects.filter(shed=shed)
        .select_related(
            "from_zone", "to_zone", "requested_by", "assigned_to", "completed_by"
        )
        .order_by("-requested_at")
    )
    return render(
        request,
        "lot/shed_move_history.html",
        {
            "title": f"Move History — {shed.serial}",
            "shed": shed,
            "tasks": tasks,
        },
    )


def _build_gmail_url(request, task: LotMoveTask) -> str:
    """Build a pre-filled Gmail compose URL for the given move task."""
    shed = task.shed
    absolute_url = request.build_absolute_uri(
        reverse("lot:move_request_detail", kwargs={"pk": task.pk})
    )

    subject = f"Move Request: {shed.serial} — {task.from_zone} to {task.to_zone}"

    description_lines = [
        f"{shed.width}x{shed.length} {shed.get_style_display()}",
    ]
    if shed.siding_color:
        description_lines.append(f"Siding: {shed.get_siding_color_display()}")
    if shed.trim_color:
        description_lines.append(f"Trim: {shed.get_trim_color_display()}")
    if shed.roofing_color:
        description_lines.append(f"Shingles: {shed.get_roofing_color_display()}")
    if shed.door_location:
        description_lines.append(f"Door Location: {shed.get_door_location_display()}")
    description_lines.append(f"NED: {'Yes' if shed.NED else 'No'}")
    if shed.customer_code:
        description_lines.append(f"Customer Code: {shed.customer_code}")

    body_parts = [
        f"Please move shed {shed.serial}.",
        "",
        f"From: {task.from_zone}",
        f"To: {task.to_zone}",
        "",
        "Description:",
        "\n".join(description_lines),
    ]

    if task.reason:
        body_parts += ["", "Reason:", task.reason]

    if task.notes:
        body_parts += ["", "Notes:", task.notes]

    body_parts += [
        "",
        "CrossCut Move Request:",
        absolute_url,
    ]

    body = "\n".join(body_parts)

    params = urllib.parse.urlencode({"su": subject, "body": body})
    return f"https://mail.google.com/mail/?view=cm&fs=1&{params}"
