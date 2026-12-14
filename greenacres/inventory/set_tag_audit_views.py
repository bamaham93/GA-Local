from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET
from inventory.models import NotificationDelivery
from inventory.services.set_tag_audit_refresh import root_scope
from inventory.set_tag_audit import report
from inventory.set_tag_models import SetTagAuditSnapshot, SetTagItem
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_report(request):
    if not request.user.is_staff:
        raise PermissionDenied
    state = request.GET.get("state", "current")
    if state not in ("current", "sold", "recent"):
        state = "current"
    try:
        n = int(request.GET.get("n", "4"))
    except ValueError:
        n = 4
    unit = "months" if request.GET.get("unit") == "months" else "weeks"
    # CSV source rows come from the existing Stock - Marietta importer.
    # Location text can be a rack, blank, or Previously Sold on those rows.
    items = (
        SetTagItem.objects.filter(
            Q(location__iexact="Marietta") | Q(source_row__isnull=False)
        )
        .select_related("collection")
        .prefetch_related("sales")
    )
    snapshots = {s.source: s.data for s in SetTagAuditSnapshot.objects.all()}
    photos = snapshots.get("photos", {})
    if photos.get("root_scope") != [list(r) for r in root_scope()]:
        snapshots["photos"] = {
            **photos,
            "complete": False,
            "error": "Approved root scope changed or not checked; refresh required",
        }
    result = report(items, snapshots, state=state, n=n, unit=unit)
    sale_keys = [
        f"set_tag_sold:{s.pk}"
        for row in result["rows"]
        if row["item"]
        for s in row["item"].sales.all()
    ]
    deliveries = {
        d.event_key: d
        for d in NotificationDelivery.objects.filter(
            event_key__in=sale_keys, channel="email"
        )
    }
    for row in result["rows"]:
        item = row["item"]
        row["links"] = []
        if item:
            for sale in item.sales.all():
                delivery = deliveries.get(f"set_tag_sold:{sale.pk}")
                row["sales"].append(
                    f"Email for sale {sale.pk}: {delivery.get_status_display() if delivery else 'Pending'}"
                )
            row["links"].extend(
                [
                    (
                        "CrossCut / sale history",
                        reverse("set_tag_detail", args=[item.pk]),
                    ),
                    (
                        "Confirm or correct links",
                        reverse("set_tag_edit", args=[item.pk]),
                    ),
                ]
            )
        if row["web"]:
            row["links"].append(("Storefront", row["web"]["url"]))
        for candidate in row.get("review_listings", []):
            row["links"].append(("Review listing identity", candidate["url"]))
        if row["folder"]:
            row["links"].append(("Photo folder", row["folder"]["url"]))
        row["stock"] = (
            (
                str(item.quantity_available) + " remaining"
                if item.quantity_confirmed
                else "Unconfirmed count"
            )
            if item
            else "No confirmed CrossCut item"
        )
    return result


@login_required
@require_GET
def audit(request):
    data = build_report(request)
    data.update(title="Website & photo audit", query=request.GET.urlencode())
    return render(request, "inventory/set_tags/audit.html", data)


@login_required
@require_GET
def audit_pdf(request):
    data = build_report(request)
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    story = []

    def paragraph(text):
        story.append(Paragraph(escape(str(text)), styles["Normal"]))

    paragraph("Website & photo audit — Marietta")
    paragraph(
        f"Filter: {data['state']}; {data['n']} {data['unit']}; as of {data['as_of'].isoformat()}"
    )
    for source, snapshot in data["sources"]:
        paragraph(
            f"{source}: {'Fresh' if snapshot['fresh'] else 'Stale / not checked'}; last success {snapshot.get('checked_at', 'never')}; attempted {snapshot.get('attempted_at', 'never')}; {snapshot.get('error', '')}"
        )
    paragraph("; ".join(f"{b}: {count}" for b, count in data["counts"]))
    for row in data["rows"]:
        story.append(Spacer(1, 12))
        paragraph(row["title"] + " — " + ", ".join(row["buckets"]))
        if row["item"]:
            paragraph(f"SKU: {row['item'].item_number}; color: {row['item'].color}")
        paragraph(row["stock"] + "; photos: " + row["photo_state"])
        paragraph("Match: " + "; ".join(row["reasons"]))
        if row["web"]:
            paragraph(
                "Website: "
                + ", ".join(row["web"]["sources"])
                + "; "
                + ", ".join(row["web"]["signals"])
            )
            for evidence in row["web"].get("evidence_by_source", []):
                paragraph(", ".join(evidence["sources"]) + ": " + evidence["text"])
        for candidate in row.get("review_listings", []):
            paragraph(
                "Unconfirmed listing: "
                + candidate.get("title", candidate["url"])
                + "; "
                + ", ".join(candidate["sources"])
                + "; "
                + ", ".join(candidate["signals"])
            )
        for text in row["flags"] + row["sales"]:
            paragraph(text)
        for label, url in row["links"]:
            absolute = request.build_absolute_uri(url)
            story.append(
                Paragraph(
                    f'<a href="{escape(absolute, {chr(34): "&quot;"})}">{escape(label)}: {escape(absolute)}</a>',
                    styles["Normal"],
                )
            )
    SimpleDocTemplate(buffer, pagesize=landscape(letter)).build(story)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="set-tag-audit.pdf"'
    return response
