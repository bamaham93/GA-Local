from django import forms
from decimal import Decimal

DENOMS = [
    ("10000", "$100"),
    ("5000",  "$50"),
    ("2000",  "$20"),
    ("1000",  "$10"),
    ("500",   "$5"),
    ("200",   "$2"),
    ("100",   "$1"),   # bills + coins combined
    ("50",    "50¢"),
    ("25",    "25¢"),
    ("10",    "10¢"),
    ("5",     "5¢"),
    ("1",     "1¢"),
]

class CashDrawerAuditForm(forms.Form):
    for code, _ in DENOMS:
        locals()[f"q_{code}"] = forms.IntegerField(min_value=0, required=False)
    pos_total = forms.DecimalField(min_value=Decimal("0.00"), max_digits=10, decimal_places=2)

    def clean(self):
        data = super().clean()
        for code, _ in DENOMS:
            data[f"q_{code}"] = data.get(f"q_{code}") or 0
        return data

    def compute(self):
        counted_cents = 0
        per_denom = {}
        for code, _ in DENOMS:
            qty = int(self.cleaned_data[f"q_{code}"])
            val_cents = int(code)            # codes are in cents already
            subtotal = qty * val_cents
            per_denom[code] = {"qty": qty, "subtotal_cents": subtotal}
            counted_cents += subtotal

        pos_cents = int(self.cleaned_data["pos_total"] * 100)
        diff_cents = counted_cents - pos_cents

        def dollars(cents: int) -> str:
            sign = "-" if cents < 0 else ""
            cents = abs(cents)
            return f"{sign}${cents//100:,}.{cents%100:02d}"

        return {
            "per_denom": per_denom,
            "counted_total": dollars(counted_cents),
            "pos_total": dollars(pos_cents),
            "difference": dollars(diff_cents),     # +over / -short
            "difference_cents": diff_cents,
        }
