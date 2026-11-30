from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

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

DENOM_LABELS = {
    "100": "$100 Bills",
    "50": "$50 Bills",
    "20": "$20 Bills",
    "10": "$10 Bills",
    "5": "$5 Bills",
    "1": "$1 Bills",
    "0.25": "Quarters ($0.25)",
    "0.10": "Dimes ($0.10)",
    "0.05": "Nickels ($0.05)",
    "0.01": "Pennies ($0.01)",
}


def _q(x: Decimal) -> Decimal:
    # Ensure 2‑decimal rounding for money
    return x.quantize(Decimal("0.01"))


def build_cash_audit_summary_rows(audit):
    """Build the denomination breakdown used by saved audit reports."""
    return [
        {
            "label": DENOM_LABELS.get(str(denom), f"${format(denom, 'f')}"),
            "count": audit.counts.get(str(denom), 0),
            "subtotal": audit.subtotals.get(str(denom), "0.00"),
        }
        for denom in DENOMS
    ]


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

        summary_rows = build_cash_audit_summary_rows(audit)

        ctx = {
            "denominations": [format(d, "f") for d in DENOMS],
            "saved_audit": audit,
            "summary_rows": summary_rows,
        }
        return render(request, "todo/cash_audit.html", ctx)

    # GET: render the entry form
    ctx = {
        # send denominations as fixed-point strings so the template shows "0.25" not "0.25M"
        "denominations": [format(d, "f") for d in DENOMS],
    }
    return render(request, "todo/cash_audit.html", ctx)
