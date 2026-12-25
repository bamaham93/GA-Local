"""Going ahead with an open problem, hand-drawn sheets, and the load's PDF (#686)."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Max
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)
from inventory.models import OrderGap, OrderNote, Shed, ShedSheet, TruckLoad
from inventory.order_views import can_note_load, can_verify
from inventory.services.order_documents import (
    BadSheet,
    current_sheets,
    load_buildsheets,
    read_sheet,
)
from inventory.services.order_readiness import (
    load_readiness,
    load_sheds,
    shed_readiness,
)
from inventory.services.order_spec import spec_fingerprint


def use_gap(title):
    """Find or add an entry on the running list. One marked fixed comes back."""
    title = " ".join(title.split())[:120]
    gap = OrderGap.objects.filter(title__iexact=title).first()
    if gap is None:
        return OrderGap.objects.create(title=title)
    if gap.fixed_at:
        gap.fixed_at = None
        gap.save(update_fields=["fixed_at"])
    return gap


def _back(request, fallback):
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)


@login_required
@require_POST
def order_note(request, subject, pk):
    if subject == "shed":
        shed, load = get_object_or_404(Shed, pk=pk), None
        allowed = can_verify(request.user, shed)
        checks = shed_readiness(shed).checks if allowed else []
        page = reverse("order_verification", args=[pk])
    elif subject == "load":
        from delivery.views import _build_review_plan

        shed, load = None, get_object_or_404(TruckLoad, pk=pk)
        allowed = can_note_load(request.user)
        checks = (
            load_readiness(load, _build_review_plan(load)[-1]).checks if allowed else []
        )
        page = reverse("load_order_readiness", args=[pk])
    else:
        raise Http404
    if not allowed:
        raise PermissionDenied
    check = next((c for c in checks if c.key == request.POST.get("check")), None)
    if check is None:
        raise Http404
    reason = request.POST.get("reason", "")
    note = " ".join(request.POST.get("note", "").split())
    gap = request.POST.get("gap", "").strip()
    if check.state in ("ready", "na"):
        messages.info(request, f"{check.name} is no longer a problem.")
    elif request.POST.get("problem") != check.detail:
        messages.error(request, f"{check.name} changed. Read it again before going ahead.")
    elif reason not in OrderNote.Reason.values or not note:
        messages.error(request, "Choose a reason and add a note.")
    elif reason == OrderNote.Reason.GAP and not gap:
        messages.error(request, "Say what CrossCut couldn't do.")
    else:
        with transaction.atomic():
            OrderNote.objects.create(
                shed=shed,
                load=load,
                check_key=check.key,
                check_name=check.name,
                problem=check.detail,
                context=check.context,
                reason=reason,
                note=note[:500],
                gap=use_gap(gap) if reason == OrderNote.Reason.GAP else None,
                created_by=request.user,
            )
        messages.success(request, f"Noted. Going ahead with {check.name.lower()} open.")
    return _back(request, page)


@login_required
@require_POST
def order_note_withdraw(request, pk):
    note = get_object_or_404(OrderNote, pk=pk)
    allowed = (
        can_verify(request.user, note.shed) if note.shed else can_note_load(request.user)
    )
    if not allowed:
        raise PermissionDenied
    if note.withdrawn_at is None:
        note.withdrawn_at = timezone.now()
        note.save(update_fields=["withdrawn_at"])
    messages.success(request, f"{note.check_name} is open again.")
    return _back(request, reverse("order_readiness"))


class SheetForm(forms.Form):
    kind = forms.ChoiceField(
        label="How to use it", choices=ShedSheet.Kind.choices, widget=forms.RadioSelect
    )
    file = forms.FileField(
        label="PDF or photo",
        widget=forms.FileInput(attrs={"accept": ".pdf,image/jpeg,image/png"}),
    )
    gap = forms.CharField(
        label="What couldn't CrossCut do?",
        max_length=120,
        required=False,
        help_text="Goes on the running list. Pick a match if one comes up.",
        widget=forms.TextInput(attrs={"list": "order-gaps", "autocomplete": "off"}),
    )
    note = forms.CharField(label="Note", max_length=500, required=False)

    def clean(self):
        data = super().clean()
        if data.get("kind") == ShedSheet.Kind.REPLACE and not data.get("gap", "").strip():
            self.add_error("gap", "Say why CrossCut's buildsheet won't do.")
        return data


@login_required
@require_http_methods(["GET", "POST"])
def shed_sheets(request, shed_id):
    shed = get_object_or_404(Shed.objects.select_related("load"), pk=shed_id)
    allowed = can_verify(request.user, shed)
    form = SheetForm(initial={"kind": ShedSheet.Kind.REPLACE})
    status = 200
    if request.method == "POST":
        if not allowed:
            raise PermissionDenied
        form = SheetForm(request.POST, request.FILES)
        if form.is_valid():
            data = form.cleaned_data
            try:
                pdf, pages = read_sheet(data["file"])
            except BadSheet as error:
                form.add_error("file", str(error))
            else:
                with transaction.atomic():
                    if data["kind"] == ShedSheet.Kind.REPLACE:
                        # One main sheet at a time. Older ones stay in the history.
                        shed.own_sheets.filter(
                            kind=data["kind"], removed_at__isnull=True
                        ).update(removed_at=timezone.now())
                    ShedSheet.objects.create(
                        shed=shed,
                        kind=data["kind"],
                        pdf=pdf,
                        pages=pages,
                        note=data["note"].strip(),
                        gap=use_gap(data["gap"]) if data["gap"].strip() else None,
                        fingerprint=spec_fingerprint(shed),
                        uploaded_by=request.user,
                    )
                messages.success(request, "Sheet saved. Open it below to check it.")
                return redirect("shed_sheets", shed_id=shed.pk)
        status = 422
    fingerprint = spec_fingerprint(shed)
    return render(
        request,
        "inventory/shed_sheets.html",
        {
            "shed": shed,
            "form": form,
            "can_edit": allowed,
            "sheets": current_sheets(shed),
            "fingerprint": fingerprint,
            "removed": shed.own_sheets.filter(removed_at__isnull=False)
            .select_related("uploaded_by")
            .defer("pdf")
            .order_by("-pk"),
            "gaps": OrderGap.objects.filter(fixed_at__isnull=True),
        },
        status=status,
    )


@login_required
@require_GET
def shed_sheet_pdf(request, pk):
    sheet = get_object_or_404(ShedSheet.objects.select_related("shed"), pk=pk)
    response = HttpResponse(bytes(sheet.pdf), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="sheet-{sheet.pk}.pdf"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def shed_sheet_remove(request, pk):
    sheet = get_object_or_404(
        ShedSheet.objects.select_related("shed").defer("pdf"), pk=pk
    )
    if not can_verify(request.user, sheet.shed):
        raise PermissionDenied
    if sheet.removed_at is None:
        sheet.removed_at = timezone.now()
        sheet.save(update_fields=["removed_at"])
        messages.success(request, "Sheet taken out of use. It is kept in the history.")
    return redirect("shed_sheets", shed_id=sheet.shed_id)


@login_required
@require_GET
def load_buildsheets_pdf(request, load_id):
    load = get_object_or_404(TruckLoad, pk=load_id)
    sheds = list(load_sheds(load))
    if not sheds:
        messages.info(request, "There are no sheds on this load.")
        return redirect("load_order_readiness", load_id=load.pk)
    return FileResponse(
        load_buildsheets(sheds),
        filename=f"Load {load.year}-{load.load_number} buildsheets.pdf",
        content_type="application/pdf",
    )


class GapForm(forms.ModelForm):
    fixed = forms.BooleanField(label="Fixed", required=False)

    class Meta:
        model = OrderGap
        fields = ("title", "link")

    def validate_constraints(self):
        """A name already on the list is allowed. The view combines the two."""


@login_required
@require_GET
def order_gaps(request):
    gaps = list(
        OrderGap.objects.annotate(
            note_count=Count("notes", distinct=True),
            sheet_count=Count("sheets", distinct=True),
            last_note=Max("notes__created_at"),
            last_sheet=Max("sheets__uploaded_at"),
        )
    )
    for gap in gaps:
        gap.uses = gap.note_count + gap.sheet_count
        gap.last_seen = max(
            (when for when in (gap.last_note, gap.last_sheet) if when),
            default=gap.created_at,
        )
    gaps.sort(key=lambda gap: (-gap.uses, gap.title.lower()))
    others = (
        OrderNote.objects.exclude(reason=OrderNote.Reason.GAP)
        .values("check_name", "reason")
        .annotate(uses=Count("pk"))
        .order_by("-uses", "check_name")
    )
    labels = dict(OrderNote.Reason.choices)
    return render(
        request,
        "inventory/order_gaps.html",
        {
            "open_gaps": [gap for gap in gaps if not gap.fixed_at],
            "fixed_gaps": [gap for gap in gaps if gap.fixed_at],
            "others": [{**row, "reason": labels[row["reason"]]} for row in others],
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def order_gap_edit(request, pk):
    gap = get_object_or_404(OrderGap, pk=pk)
    allowed = can_note_load(request.user)
    form = GapForm(instance=gap, initial={"fixed": bool(gap.fixed_at)})
    if request.method == "POST":
        if not allowed:
            raise PermissionDenied
        form = GapForm(request.POST, instance=gap)
        if form.is_valid():
            title = " ".join(form.cleaned_data["title"].split())
            with transaction.atomic():
                same = OrderGap.objects.filter(title__iexact=title).exclude(pk=pk).first()
                if same:
                    gap.notes.update(gap=same)
                    gap.sheets.update(gap=same)
                    OrderGap.objects.filter(pk=pk).delete()
                    messages.success(request, f"Combined with “{same.title}”.")
                    return redirect("order_gap_edit", pk=same.pk)
                gap = form.save(commit=False)
                gap.title = title
                if form.cleaned_data["fixed"]:
                    gap.fixed_at = gap.fixed_at or timezone.now()
                else:
                    gap.fixed_at = None
                gap.save()
            messages.success(request, "Saved.")
            return redirect("order_gaps")
    return render(
        request,
        "inventory/order_gap.html",
        {
            "gap": gap,
            "form": form,
            "can_edit": allowed,
            "notes": gap.notes.select_related("shed", "load", "created_by"),
            "sheets": gap.sheets.select_related("shed", "uploaded_by")
            .defer("pdf")
            .order_by("-pk"),
        },
        status=422 if form.errors else 200,
    )
