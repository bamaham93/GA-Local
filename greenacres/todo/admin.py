# admin.py
from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.utils.html import format_html
from django.utils.timezone import localtime

from .models import CashAudit


def _recalc_from_json(obj: CashAudit):
    """
    Best-effort recalculation of total from JSON.
    Returns (new_total or None, warning_text or None).
    """
    # Prefer 'subtotals' if present and looks numeric
    try:
        if isinstance(obj.subtotals, dict) and obj.subtotals:
            total = Decimal("0.00")
            for v in obj.subtotals.values():
                # accept numbers or strings
                total += Decimal(str(v or 0))
            return total.quantize(Decimal("0.01")), None
        elif isinstance(obj.counts, dict) and obj.counts:
            total = Decimal("0.00")
            for denom_str, count in obj.counts.items():
                # denom key might be "0.25", "1", "5" etc; also tolerate numeric keys
                denom = Decimal(str(denom_str))
                qty = Decimal(str(count or 0))
                total += denom * qty
            return total.quantize(Decimal("0.01")), None
        else:
            return None, "No counts/subtotals JSON to recalc from."
    except (InvalidOperation, TypeError, ValueError) as e:
        return None, f"Recalc error: {e}"


class HasDiscrepancyFilter(admin.SimpleListFilter):
    title = "has discrepancy"
    parameter_name = "has_diff"

    def lookups(self, request, model_admin):
        return (("yes", "Yes"), ("no", "No"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(difference=Decimal("0.00"))
        if self.value() == "no":
            return queryset.filter(difference=Decimal("0.00"))
        return queryset


@admin.register(CashAudit)
class CashAuditAdmin(admin.ModelAdmin):
    date_hierarchy = "created_at"
    ordering = ("-created_at", "-id")
    list_select_related = ("user",)

    list_display = (
        "id",
        "created_local",
        "user",
        "total_display",
        "ebms_display",
        "difference_badge",
        "notes_short",
    )
    list_filter = ("user", HasDiscrepancyFilter, "created_at")
    search_fields = ("id", "user__username", "notes")
    readonly_fields = (
        "created_local",
        "counts_pretty",
        "subtotals_pretty",
        "total",
        "difference",
    )
    fieldsets = (
        (None, {"fields": ("created_local", "user", "notes")}),
        ("Money", {"fields": ("total", "ebms_balance", "difference")}),
        ("Details (JSON)", {"fields": ("counts_pretty", "subtotals_pretty")}),
    )
    actions = ("recalculate_from_json",)

    # Displays
    @admin.display(description="Created")
    def created_local(self, obj):
        return localtime(obj.created_at).strftime("%Y-%m-%d %H:%M")

    @admin.display(description="Total")
    def total_display(self, obj):
        return f"${obj.total:,.2f}"

    @admin.display(description="EBMS Balance")
    def ebms_display(self, obj):
        return f"${obj.ebms_balance:,.2f}"

    @admin.display(description="Diff")
    def difference_badge(self, obj):
        # Derive live from fields to avoid showing any stale stored 'difference'
        val = (obj.total - obj.ebms_balance).quantize(Decimal("0.01"))
        css = "color:#dc3545;font-weight:600" if val != 0 else "color:#198754;"
        return format_html('<span style="{}">{}</span>', css, f"${val:,.2f}")

    @admin.display(description="Counts")
    def counts_pretty(self, obj):
        return self._json_pre(obj.counts)

    @admin.display(description="Subtotals")
    def subtotals_pretty(self, obj):
        return self._json_pre(obj.subtotals)

    @staticmethod
    def _json_pre(data):
        from django.utils.safestring import mark_safe

        if not data:
            return mark_safe("<pre><em>(empty)</em></pre>")
        if isinstance(data, dict):
            lines = []
            for k in sorted(data.keys(), key=lambda x: str(x)):
                lines.append(f"{k}: {data[k]}")
            body = "\n".join(lines)
        else:
            body = str(data)
        return mark_safe(
            "<pre style='max-height:18rem;overflow:auto;margin:0'>{}</pre>".format(body)
        )

    @admin.display(description="Notes")
    def notes_short(self, obj):
        if not obj.notes:
            return "—"
        txt = obj.notes.strip().replace("\n", " ")
        return (txt[:70] + "…") if len(txt) > 73 else txt

    # Save hook: only attach user + recompute 'difference' (not 'total')
    def save_model(self, request, obj, form, change):
        if not obj.user and request.user.is_authenticated:
            obj.user = request.user
        # Always re-derive difference from the two authoritative fields
        obj.difference = (obj.total - obj.ebms_balance).quantize(Decimal("0.01"))
        super().save_model(request, obj, form, change)

    # Admin action: opt-in recalc from JSON for selected rows
    def recalculate_from_json(self, request, queryset):
        updated, skipped = 0, 0
        for obj in queryset:
            new_total, warn = _recalc_from_json(obj)
            if new_total is None:
                skipped += 1
                if warn:
                    messages.warning(request, f"#{obj.pk}: {warn}")
                continue
            if new_total != obj.total:
                old_total = obj.total
                obj.total = new_total
                obj.difference = (obj.total - obj.ebms_balance).quantize(
                    Decimal("0.01")
                )
                obj.save(update_fields=["total", "difference"])
                updated += 1
                messages.info(
                    request,
                    f"#{obj.pk}: total {old_total:.2f} → {new_total:.2f}, diff now {obj.difference:.2f}",
                )
        if updated:
            messages.success(request, f"Recalculated {updated} audit(s) from JSON.")
        if skipped and not updated:
            messages.info(request, f"No changes applied. Skipped {skipped} audit(s).")

    recalculate_from_json.short_description = "Recalculate totals from JSON"
