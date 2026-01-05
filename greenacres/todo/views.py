from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import CashAudit

DENOMS = [
    Decimal("100"),
    Decimal("50"),
    Decimal("20"),
    Decimal("10"),
    Decimal("5"),
    Decimal("1"),
    Decimal("0.25"),
    Decimal("0.10"),
    Decimal("0.05"),
    Decimal("0.01"),
]


def _q(x: Decimal) -> Decimal:
    # Ensure 2‑decimal rounding for money
    return x.quantize(Decimal("0.01"))


def todo_index(request):
    return render(request, "todo/todo_index.html")


@login_required
def cash_audit(request):
    if request.method == "POST":
        denom_strs = request.POST.getlist("denom[]")
        count_strs = request.POST.getlist("count[]")

        counts = {}
        subtotals = {}
        total = Decimal("0.00")

        for d_str, c_str in zip(denom_strs, count_strs):
            # skip malformed denominations silently
            try:
                d = Decimal(d_str)
            except Exception:
                continue

            # coerce count to int; treat blanks/non-ints as 0
            try:
                c = int(c_str or 0)
            except ValueError:
                c = 0

            counts[str(d)] = c
            val = _q(d * c)
            # store as string for JSONField stability
            subtotals[str(d)] = str(val)
            total += val

        total = _q(total)
        ebms_balance = _q(Decimal(request.POST.get("ebms_balance") or "0"))
        difference = _q(total - ebms_balance)

        audit = CashAudit.objects.create(
            user=request.user,
            counts=counts,
            subtotals=subtotals,
            total=total,
            ebms_balance=ebms_balance,
            difference=difference,
            notes=request.POST.get("notes", ""),
        )
        return redirect("todo:todo_index")

    # GET: render the entry form
    ctx = {
        # send denominations as fixed-point strings so the template shows "0.25" not "0.25M"
        "denominations": [format(d, "f") for d in DENOMS],
    }
    return render(request, "todo/cash_audit.html", ctx)
