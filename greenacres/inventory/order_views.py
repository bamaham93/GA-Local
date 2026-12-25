"""Compare a shed with its order, and see what is left before ordering (issue #686)."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods
from inventory.designer_update import can_access_store
from inventory.floorplan_svg import floorplan_svg
from inventory.models import OrderGap, OrderNote, OrderVerification, Shed, TruckLoad
from inventory.services.order_readiness import (
    LABELS,
    load_readiness,
    load_sheds,
    shed_readiness,
)
from inventory.services.order_spec import (
    is_stock,
    snapshot,
    spec_fingerprint,
)
from stores.helpers import is_admin, is_management

ANSWERS = (
    ("matches", "Matches"),
    ("differs", "Differs"),
    ("absent", "Not on invoice"),
    ("irrelevant", "Doesn't apply"),
)
PASSING = {"matches", "irrelevant"}


def can_verify(user, shed):
    return is_management(user) or is_admin(user) or can_access_store(user, shed)


class VerificationForm(forms.ModelForm):
    class Meta:
        model = OrderVerification
        fields = (
            "invoice_number",
            "invoice_date",
            "salesperson",
            "missing_from_crosscut",
            "handwritten_notes",
        )
        widgets = {
            "invoice_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "missing_from_crosscut": forms.Textarea(attrs={"rows": 3}),
            "handwritten_notes": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "invoice_number": "Invoice number",
            "missing_from_crosscut": "On the invoice but not in CrossCut",
            "handwritten_notes": "Handwritten notes on the invoice",
        }
        help_texts = {
            "missing_from_crosscut": "Anything here is recorded as a difference.",
            "handwritten_notes": (
                "Copy them exactly, even if you are unsure. Leave out addresses, "
                "phone numbers and payment details."
            ),
        }

    def __init__(self, *args, stock=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.stock = stock
        if stock:
            for name in ("invoice_number", "invoice_date", "salesperson"):
                del self.fields[name]
            self.fields["missing_from_crosscut"].label = "Missing from CrossCut"
            self.fields["handwritten_notes"].label = "Other notes"
        else:
            self.fields["invoice_number"].required = True
        for form_field in self.fields.values():
            form_field.widget.attrs["class"] = "form-control"

    def clean_invoice_date(self):
        value = self.cleaned_data["invoice_date"]
        # EBMS prints 12/30/1899 where it has no date.
        return None if value and value.year < 1990 else value


@login_required
@require_http_methods(["GET", "POST"])
def order_verification(request, shed_id):
    shed = get_object_or_404(Shed.objects.select_related("store", "load"), pk=shed_id)
    stock = is_stock(shed)
    allowed = can_verify(request.user, shed)
    readiness = shed_readiness(shed)
    lines, fingerprint = readiness.lines, spec_fingerprint(shed)
    previous = readiness.verification
    keep = previous if previous and (previous.basis == "stock") == stock else None
    same_spec = bool(keep and keep.fingerprint == fingerprint)
    # Answers carry over only while they describe the specification on the page.
    answers = {}
    if same_spec:
        answers = {item["key"]: item for item in keep.line_results}
    problem, status = "", 200
    initial = {}
    if keep:
        initial = {
            "invoice_number": keep.invoice_number,
            "invoice_date": keep.invoice_date,
            "salesperson": keep.salesperson,
            "handwritten_notes": keep.handwritten_notes,
            "missing_from_crosscut": keep.missing_from_crosscut,
        }
    form = VerificationForm(stock=stock, initial=initial)

    if request.method == "POST":
        if not allowed:
            raise PermissionDenied
        form = VerificationForm(request.POST, stock=stock)
        valid = {value for value, _ in ANSWERS}
        answers = {
            line.key: {
                "key": line.key,
                "answer": request.POST.get(f"answer-{line.key}", ""),
                "comment": request.POST.get(f"comment-{line.key}", "").strip()[:300],
            }
            for line in lines
        }
        unanswered = [
            line.title for line in lines if answers[line.key]["answer"] not in valid
        ]
        if not (shed.customer_code or "").strip():
            problem = (
                "Enter a customer ID, or GAGA for stock, before recording a comparison."
            )
        elif request.POST.get("fingerprint") != fingerprint:
            problem = (
                "This shed changed after you opened the page. Nothing was recorded. "
                "Check the updated lines below."
            )
            answers = {}
        elif unanswered:
            problem = "Choose an answer for: " + ", ".join(unanswered) + "."
        elif form.is_valid():
            missing = form.cleaned_data["missing_from_crosscut"].strip()
            matches = not missing and all(
                item["answer"] in PASSING for item in answers.values()
            )
            with transaction.atomic():
                record = form.save(commit=False)
                record.shed = shed
                record.basis = "stock" if stock else "invoice"
                record.result = "matches" if matches else "differs"
                record.line_results = list(answers.values())
                record.specification = snapshot(lines)
                record.fingerprint = fingerprint
                record.verified_by = request.user
                record.save()
            if matches:
                messages.success(request, f"{shed.serial} is recorded as matching.")
            else:
                messages.warning(
                    request,
                    f"Differences recorded for {shed.serial}. Correct them, then compare again.",
                )
            return redirect("order_verification", shed_id=shed.pk)
        else:
            problem = "Check the highlighted fields."
        status = 422 if problem else 200

    rows = [(line, answers.get(line.key, {})) for line in lines]
    return render(
        request,
        "inventory/order_verification.html",
        {
            "shed": shed,
            "stock": stock,
            "readiness": readiness,
            "rows": rows,
            "form": form,
            "answers": ANSWERS,
            "problem": problem,
            "fingerprint": fingerprint,
            "can_verify": allowed,
            "gaps": OrderGap.objects.filter(fixed_at__isnull=True),
            "reasons": OrderNote.Reason.choices,
            "floorplan": floorplan_svg(shed),
            "layout": "shipped" if request.GET.get("layout") == "shipped" else "quan",
            "unplaced": [line for line in lines if line.missing],
            "history": shed.order_verifications.select_related("verified_by")[:10],
            "current": keep,
        },
        status=status,
    )


def can_note_load(user):
    from delivery.views import can_manage_load

    return can_manage_load(user)


def _note_choices(rows, user):
    for row in rows:
        row.can_note = can_verify(user, row.subject)
    return {
        "gaps": OrderGap.objects.filter(fixed_at__isnull=True),
        "reasons": OrderNote.Reason.choices,
    }


def _filtered(items, show):
    return [item for item in items if item.open_checks] if show == "open" else items


@login_required
@require_GET
def order_readiness(request):
    """Every To Order shed, whether or not it is on a load."""
    sheds = (
        Shed.objects.filter(status=Shed.Status.TO_ORDER)
        .exclude(po_shipping_link__received_quantity__gt=0)
        .select_related("load", "reviewed_by_1", "reviewed_by_2")
        .prefetch_related("options")
        .order_by("serial")
    )
    show = "open" if request.GET.get("show") == "open" else "all"
    rows = [shed_readiness(shed) for shed in sheds]
    counts = {state: sum(row.state == state for row in rows) for state in LABELS}
    return render(
        request,
        "inventory/order_readiness.html",
        {
            "heading": "Order Readiness",
            "rows": _filtered(rows, show),
            "total": len(rows),
            "counts": [(LABELS[key], n) for key, n in counts.items() if n],
            "show": show,
            **_note_choices(rows, request.user),
        },
    )


@login_required
@require_GET
def load_order_readiness(request, load_id):
    from delivery.views import _build_review_plan

    load = get_object_or_404(TruckLoad, pk=load_id)
    visualization = _build_review_plan(load)[-1]
    show = "open" if request.GET.get("show") == "open" else "all"
    rows = [shed_readiness(shed) for shed in load_sheds(load)]
    return render(
        request,
        "inventory/order_readiness.html",
        {
            "heading": f"Order Readiness: Load {load.year}-{load.load_number}",
            "load": load,
            "load_readiness": load_readiness(load, visualization),
            "rows": _filtered(rows, show),
            "total": len(rows),
            "show": show,
            "can_note_load": can_note_load(request.user),
            **_note_choices(rows, request.user),
        },
    )
