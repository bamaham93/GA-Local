import logging
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import quote_plus, urlencode

from accounts.forms import EmailCredentialTestForm, StaffUserEmailCredentialForm
from accounts.models import UserEmailCredential
from accounts.services import (
    build_user_smtp_test_email,
    format_email_recipients,
    resolve_operational_smtp_sender,
    send_user_email_credential_test,
)
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import validate_email
from django.db.utils import OperationalError, ProgrammingError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils import timezone as django_timezone
from django.views.decorators.cache import cache_page
from inventory.models import ChecklistItemState, Shed
from inventory.services.checklist_summaries import annotate_shed_checklist_summaries
from inventory.services.operational_email import (
    record_operational_email_attempt,
    send_operational_email,
    smtp_backend_status,
)
from inventory.services.operational_notifications import (
    send_sold_shed_ntfy_test,
    send_sold_shed_workflow_test_email,
)
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .email_poc import fetch_recent_subjects, html_to_plain_text
from .forms import (
    InventoryCountImportForm,
    InventoryCountManualForm,
    StaffEmailComposeForm,
)
from .inventory_count_explainer import (
    check_inventory_count_row,
    flow_caption,
    format_quantity,
    make_manual_row,
    parse_inventory_count_export,
    plain_text_explanation,
    summarize_findings,
)
from .InventoryInterface import (
    _normalize_alias_map,
    _resolve_serial,
    _serial_key,
    compare_shed_lists,
    get_inventory,
    get_website_listings,
)
from .listing_prices import save_shed_listing_prices
from .listings_cache import get_listings, store_listings
from .models import SerialAlias

logger = logging.getLogger(__name__)
User = get_user_model()

GMAIL_COMPOSE_URL = "https://mail.google.com/mail/u/0/"
DISCREPANCY_EMAIL_RECIPIENT = "mperr@greenacres.info"


def _count_finding_context(finding):
    return {
        "severity": finding.severity,
        "severity_class": {
            "error": "danger",
            "attention": "warning",
            "note": "info",
        }[finding.severity],
        "code": finding.code,
        "headline": finding.headline,
        "look_for": finding.look_for,
    }


def _count_row_context(row):
    findings = check_inventory_count_row(row)
    return {
        "product_id": row.product_id,
        "description": row.description,
        "flow": row.as_flow_data(),
        "findings": [_count_finding_context(finding) for finding in findings],
        "plain_text": plain_text_explanation(row),
        "caption": flow_caption(row, findings),
        "open_purchase_orders": format_quantity(row.open_purchase_orders),
        "open_sales_orders": format_quantity(row.open_sales_orders),
    }


@login_required
def inventory_count_explainer(request):
    """Explain one EBMS Count row or build a diagnostic worklist from an export."""
    manual_form = InventoryCountManualForm(prefix="manual")
    import_form = InventoryCountImportForm(prefix="import")
    manual_result = None
    import_result = None

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "manual":
            manual_form = InventoryCountManualForm(request.POST, prefix="manual")
            if manual_form.is_valid():
                manual_result = _count_row_context(
                    make_manual_row(
                        product_id=manual_form.cleaned_data["product_id"],
                        processed=manual_form.cleaned_data["processed"],
                        ordered_in=manual_form.cleaned_data["ordered_in"],
                        received=manual_form.cleaned_data["received"],
                        ordered_out=manual_form.cleaned_data["ordered_out"],
                        shipped=manual_form.cleaned_data["shipped"],
                        net_ordered=manual_form.cleaned_data["net_ordered"],
                        on_hand=manual_form.cleaned_data["on_hand"],
                    )
                )
                manual_result["warehouse"] = manual_form.cleaned_data["warehouse"]
        elif action == "import":
            import_form = InventoryCountImportForm(
                request.POST, request.FILES, prefix="import"
            )
            if import_form.is_valid():
                uploaded_file = import_form.cleaned_data["export_file"]
                raw_export = uploaded_file.read()
                export_text = raw_export.decode("utf-8-sig", errors="replace")
                parsed = parse_inventory_count_export(export_text)
                if not parsed.rows:
                    import_form.add_error(
                        "export_file",
                        "No Count-tab product rows were found in this file. Export the full EBMS Count report and try again.",
                    )
                else:
                    worklist = [
                        _count_row_context(row)
                        for row in parsed.rows
                        if check_inventory_count_row(row)
                    ]
                    severity_order = {"error": 0, "attention": 1, "note": 2}
                    worklist.sort(
                        key=lambda item: min(
                            severity_order[finding["severity"]]
                            for finding in item["findings"]
                        )
                    )
                    import_result = {
                        "warehouse": import_form.cleaned_data["warehouse"],
                        "export_date": import_form.cleaned_data["export_date"],
                        "filename": uploaded_file.name,
                        "rows_imported": len(parsed.rows),
                        "warnings": parsed.warnings,
                        "totals_match": parsed.totals_match,
                        "worklist": worklist,
                        "summary": summarize_findings(parsed.rows),
                    }

    return render(
        request,
        "webtools/inventory_count_explainer.html",
        {
            "title": "Inventory Count Explainer",
            "manual_form": manual_form,
            "import_form": import_form,
            "manual_result": manual_result,
            "import_result": import_result,
        },
    )


def _smtp_test_recipient(request):
    default_recipient = getattr(settings, "CROSSCUT_SMTP_TEST_RECIPIENT", "")
    if request.method == "POST" and request.POST.get("action", "send") == "send":
        return request.POST.get("recipient", "").strip()
    return default_recipient


def _build_smtp_test_email(request, smtp_sender):
    sent_at = django_timezone.localtime()
    environment = getattr(settings, "CROSSCUT_DISCOVERY_ENV", "unknown")
    sender = smtp_sender.get("from_email", "")
    recipient = _smtp_test_recipient(request)
    timestamp = sent_at.strftime("%Y-%m-%d %H:%M:%S %Z")
    subject = f"CrossCut SMTP test - {environment} - {timestamp}"
    body = "\n".join(
        [
            "CrossCut SMTP delivery is working.",
            "",
            f"Environment: {environment}",
            f"User: {request.user.get_username()}",
            f"Server timestamp: {timestamp}",
            f"Sender: {sender}",
            f"Recipient: {recipient}",
        ]
    )
    if request.method == "POST" and request.POST.get("action", "send") == "send":
        body = request.POST.get("body", body)
    html_body = render_to_string(
        "emails/smtp_test.html",
        {
            "preheader": "CrossCut SMTP delivery is working.",
            "title": "SMTP Delivery Test",
            "eyebrow": "CrossCut Webtools",
            "lead": "CrossCut SMTP delivery is working.",
            "body": body,
            "details": [
                ("Environment", environment),
                ("User", request.user.get_username()),
                ("Server timestamp", timestamp),
                ("Sender", sender),
                ("Recipient", recipient),
            ],
            "footer_year": sent_at.year,
        },
    )
    return {
        "subject": subject,
        "body": body,
        "html_body": html_body,
        "from_email": sender,
        "recipient": recipient,
        "sent_at": sent_at,
        "environment": environment,
    }


@login_required
def staff_email_subjects(request):
    if not request.user.is_staff:
        return HttpResponse(
            "You do not have permission to access this page.", status=403
        )

    subjects, mailbox_error = fetch_recent_subjects()
    return render(
        request,
        "webtools/staff_email_subjects.html",
        {
            "title": "Received Email Subjects",
            "subjects": subjects,
            "mailbox_error": mailbox_error,
        },
    )


@login_required
def staff_email_compose(request):
    if not request.user.is_staff:
        return HttpResponse(
            "You do not have permission to access this page.", status=403
        )

    form = StaffEmailComposeForm(request.POST or None)
    safe_editor_html = ""
    if request.method == "POST" and form.is_valid():
        safe_editor_html = form.cleaned_data["body_html"]
        smtp_sender = resolve_operational_smtp_sender(request.user)
        if not smtp_sender["configured"]:
            form.add_error(
                None,
                "Email sending is not configured. Ask an administrator to check "
                "CrossCut's email settings.",
            )
        else:
            accepted, _sent_count, _error, _details = send_operational_email(
                subject=form.cleaned_data["subject"],
                body=html_to_plain_text(safe_editor_html),
                html_body=safe_editor_html,
                from_email=smtp_sender["from_email"],
                recipient=form.cleaned_data["recipients"],
                log_label="Staff free-form email",
                smtp_username=smtp_sender["smtp_username"],
                smtp_password=smtp_sender["smtp_password"],
            )
            if accepted:
                messages.success(request, "Email accepted by the mail server.")
                return redirect("webtools_staff_email_compose")
            messages.error(
                request,
                "Email could not be sent. Your message is still here; check the "
                "mail settings or try again later.",
            )

    if request.method == "POST" and not safe_editor_html:
        safe_editor_html = form.cleaned_data.get("body_html", "")
    return render(
        request,
        "webtools/staff_email_compose.html",
        {
            "title": "Compose Email",
            "form": form,
            "safe_editor_html": safe_editor_html,
        },
    )


@login_required
def email_test(request):
    if not request.user.is_staff:
        return HttpResponse(
            "You do not have permission to access this page.", status=403
        )

    error_message = ""
    smtp_sender = resolve_operational_smtp_sender(request.user)
    email = _build_smtp_test_email(request, smtp_sender)
    backend_status = {
        **smtp_backend_status(),
        "sender_configured": smtp_sender["configured"],
        "sender_email": smtp_sender.get("from_email", ""),
        "sender_source": smtp_sender.get("sender_source", ""),
        "credential_user": smtp_sender.get("credential_user", ""),
        "credential_error": smtp_sender.get("error", ""),
    }

    if request.method == "POST":
        validation_errors = []
        if not smtp_sender["configured"]:
            record_operational_email_attempt(
                log_label="CrossCut SMTP test email",
                status="failed",
                subject=email["subject"],
                from_email="",
                recipient=email["recipient"],
                smtp_username="",
                error_message=str(smtp_sender["error"]),
                details={
                    "error_type": "CredentialConfigurationError",
                    "sender_source": smtp_sender["sender_source"],
                },
            )
            validation_errors.append(str(smtp_sender["error"]))
        try:
            validate_email(email["recipient"])
        except ValidationError:
            validation_errors.append("Enter a valid To email address.")

        if validation_errors:
            error_message = " ".join(validation_errors)
            messages.error(request, error_message)
        else:
            accepted, sent_count, error_message, _details = send_operational_email(
                subject=email["subject"],
                body=email["body"],
                html_body=email["html_body"],
                from_email=email["from_email"],
                recipient=email["recipient"],
                log_label="CrossCut SMTP test email",
                smtp_username=smtp_sender["smtp_username"],
                smtp_password=smtp_sender["smtp_password"],
            )
            credential = smtp_sender.get("credential")
            if not accepted:
                error_message = error_message.replace(
                    "SMTP email failed", "SMTP test email failed", 1
                )
                if credential:
                    credential.mark_test_failure(error_message)
                messages.error(request, error_message)
            else:
                if credential:
                    credential.mark_test_success()
                messages.success(
                    request,
                    (
                        "SMTP server accepted "
                        f"{sent_count} message(s) at "
                        f"{email['sent_at'].strftime('%Y-%m-%d %H:%M:%S %Z')} "
                        f"to {email['recipient']}."
                    ),
                )

    return render(
        request,
        "webtools/email_test.html",
        {
            "title": "SMTP Email Test",
            "email": email,
            "backend_status": backend_status,
            "error_message": error_message,
        },
    )


@login_required
def email_credentials(request):
    if not request.user.is_staff:
        return HttpResponse(
            "You do not have permission to access this page.", status=403
        )

    selected_user = None
    selected_user_id = request.POST.get("user") or request.GET.get("user")
    if selected_user_id:
        selected_user = User.objects.filter(pk=selected_user_id).first()
    if not selected_user:
        selected_user = request.user

    credential = UserEmailCredential.objects.filter(user=selected_user).first()
    credential_encryption_ready = bool(
        getattr(settings, "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY", "")
    )
    credential_form = StaffUserEmailCredentialForm(instance=credential)
    credential_form.fields["user"].initial = selected_user
    test_initial = {"recipient": selected_user.email or request.user.email}
    if credential:
        _subject, test_initial["body"] = build_user_smtp_test_email(
            credential=credential,
            actor=request.user,
            recipients=[test_initial["recipient"]],
        )
    test_form = EmailCredentialTestForm(initial=test_initial)

    if request.method == "POST":
        action = request.POST.get("action", "save_email_credential")
        if action == "test_email_credential":
            test_form = EmailCredentialTestForm(request.POST)
            if not credential:
                messages.error(
                    request, "Save an SMTP credential before sending a test."
                )
            elif test_form.is_valid():
                recipients = test_form.cleaned_data["recipient"]
                if not recipients:
                    test_form.add_error(
                        "recipient", "Enter at least one To email address."
                    )
                    messages.error(request, "Enter at least one To email address.")
                else:
                    accepted, sent_count, error_message = (
                        send_user_email_credential_test(
                            credential=credential,
                            actor=request.user,
                            recipients=recipients,
                            body=test_form.cleaned_data["body"],
                        )
                    )
                    if accepted:
                        messages.success(
                            request,
                            (
                                "SMTP server accepted "
                                f"{sent_count} test message(s) to "
                                f"{format_email_recipients(recipients)}."
                            ),
                        )
                    else:
                        messages.error(request, error_message)
        elif action == "test_sold_shed_email_credential":
            test_form = EmailCredentialTestForm(request.POST)
            if test_form.is_valid():
                result = send_sold_shed_workflow_test_email(
                    user=selected_user,
                    extra_targets=test_form.cleaned_data["recipient"],
                )
                if result["accepted"]:
                    messages.success(
                        request,
                        (
                            "SMTP server accepted the sold-shed workflow test email to "
                            f"{format_email_recipients(result['targets'])}."
                        ),
                    )
                else:
                    messages.error(request, result["message"])
        elif action == "test_sold_shed_ntfy":
            delivery = send_sold_shed_ntfy_test()
            if delivery.status == delivery.Status.SENT:
                messages.success(
                    request,
                    f"TEST ntfy notification sent to {delivery.target}.",
                )
            elif delivery.status == delivery.Status.SKIPPED:
                messages.error(
                    request,
                    (
                        "TEST ntfy notification was skipped: "
                        f"{delivery.error or 'check ntfy settings'}"
                    ),
                )
            else:
                messages.error(
                    request,
                    (
                        f"TEST ntfy notification failed for {delivery.target}: "
                        f"{delivery.error or 'unknown error'}"
                    ),
                )
        else:
            credential_form = StaffUserEmailCredentialForm(
                request.POST,
                instance=credential,
            )
            if credential_form.is_valid():
                try:
                    credential = credential_form.save()
                except ImproperlyConfigured as exc:
                    messages.error(request, str(exc))
                else:
                    selected_user = credential.user
                    messages.success(
                        request,
                        f"SMTP credential saved for {selected_user.get_username()}.",
                    )
                    credential_form = StaffUserEmailCredentialForm(instance=credential)
                    credential_form.fields["user"].initial = selected_user
            else:
                messages.error(
                    request,
                    "SMTP credential was not saved. Check the highlighted fields.",
                )

    credentials = UserEmailCredential.objects.select_related("user").order_by(
        "user__username"
    )
    return render(
        request,
        "webtools/email_credentials.html",
        {
            "title": "SMTP Credentials",
            "selected_user": selected_user,
            "email_credential": credential,
            "email_credential_form": credential_form,
            "email_credential_test_form": test_form,
            "credentials": credentials,
            "credential_encryption_ready": credential_encryption_ready,
        },
    )


def _inventory_serials(inventory):
    return [
        getattr(shed, "serial", None)
        for shed in inventory
        if getattr(shed, "serial", None)
    ]


def _annotate_aliases(items, alias_map, inventory_serials=None):
    """
    For each web dict in *items*, if its serial is a photo alias, add
    ``photo_serial`` (the raw alias) and ``resolved_serial`` (the canonical
    inventory serial) keys so templates can display both.
    """
    out = []
    for w in items:
        orig = (w.get("serial") or "").strip()
        resolved = _resolve_serial(orig, alias_map, inventory_serials)
        if resolved and _serial_key(resolved) != _serial_key(orig):
            w = {**w, "photo_serial": orig, "resolved_serial": resolved}
        out.append(w)
    return out


def _attach_checklist_summaries(
    web_items, alias_map, summary_by_serial, inventory_serials=None
):
    for item in web_items:
        raw = (item.get("resolved_serial") or item.get("serial") or "").strip()
        serial = _resolve_serial(raw, alias_map, inventory_serials)
        summary = summary_by_serial.get(_serial_key(serial))
        if summary:
            item["checklist_summary"] = summary
    return web_items


def _resolved_listing_serial(item, alias_map, inventory_serials=None):
    raw = (item.get("resolved_serial") or item.get("serial") or "").strip()
    return _resolve_serial(raw, alias_map, inventory_serials)


def _split_clearance_listings(clearance_items, inventory, alias_map):
    inventory_serials = _inventory_serials(inventory)
    inventory_serial_keys = {_serial_key(serial) for serial in inventory_serials}
    clearance_matches = []
    clearance_unmatched = []

    for item in clearance_items:
        resolved = _resolved_listing_serial(item, alias_map, inventory_serials)
        annotated_item = _annotate_aliases([item], alias_map, inventory_serials)[0]
        if _serial_key(resolved) in inventory_serial_keys:
            clearance_matches.append(annotated_item)
        else:
            clearance_unmatched.append(annotated_item)

    return clearance_matches, clearance_unmatched


def _remove_inventory_listed_on_clearance(
    inventory_only, clearance_matches, alias_map, inventory_serials=None
):
    clearance_inventory_serials = {
        _serial_key(_resolved_listing_serial(item, alias_map, inventory_serials))
        for item in clearance_matches
        if _resolved_listing_serial(item, alias_map, inventory_serials)
    }
    remaining_inventory = []
    removed_serials = set()

    for shed in inventory_only:
        serial = getattr(shed, "serial", None)
        if _serial_key(serial) in clearance_inventory_serials:
            removed_serials.add(serial)
        else:
            remaining_inventory.append(shed)

    return remaining_inventory, removed_serials


def _dedupe_listings_by_resolved_serial(items, alias_map, inventory_serials=None):
    deduped = []
    seen_serials = set()
    for item in items:
        serial = _resolved_listing_serial(item, alias_map, inventory_serials)
        serial_key = _serial_key(serial)
        if not serial_key or serial_key in seen_serials:
            continue
        seen_serials.add(serial_key)
        deduped.append(item)
    return deduped


def _build_gmail_compose_url(*, subject, body):
    """Return a Gmail compose URL with the recipient, subject, and body filled in."""
    return f"{GMAIL_COMPOSE_URL}?" + urlencode(
        {
            "fs": "1",
            "tf": "cm",
            "to": DISCREPANCY_EMAIL_RECIPIENT,
            "su": subject,
            "body": body,
        },
        quote_via=quote_plus,
    )


def _annotate_discrepancy_cards(items, *, crosscut_status, email_subject, email_body):
    """Add display status fields and a prefilled Gmail compose link to discrepancy items."""
    annotated = []
    for item in items:
        serial = (
            item.get("resolved_serial") or item.get("serial") or "Unknown Serial"
        ).strip()
        website_status = (item.get("status") or "").strip() or "Unknown"
        annotated.append(
            {
                **item,
                "crosscut_status": crosscut_status,
                "website_status": website_status,
                "gmail_compose_url": _build_gmail_compose_url(
                    subject=email_subject,
                    body=email_body.format(
                        serial=serial,
                        crosscut_status=crosscut_status,
                        website_status=website_status,
                    ),
                ),
            }
        )
    return annotated


def _split_sold_discrepancies(web_only, inventory_and_web):
    """
    Detect sold-status mismatches between CrossCut (DB) and the website.

    Returns a 4-tuple:
      (filtered_web_only, filtered_inventory_and_web,
       sold_in_cc_active_on_web, sold_on_web_active_in_cc)

    * sold_in_cc_active_on_web  – shed is SOLD in CrossCut but the website
      still lists it as available (not sold).  Pulled out of *web_only* before
      the generic sold-item filter so the discrepancy isn't silently dropped.
    * sold_on_web_active_in_cc  – website shows the shed as "sold" but
      CrossCut still has it as Inventory.  Pulled out of *inventory_and_web*.
    """
    sold_serials = frozenset(
        _serial_key(serial)
        for serial in Shed.objects.filter(status=Shed.Status.SOLD).values_list(
            "serial", flat=True
        )
    )

    # Case A: Sold in CrossCut, active on website
    sold_in_cc_active_on_web = []
    remaining_web_only = []
    for w in web_only:
        web_status = (w.get("status") or "").strip().lower()
        resolved = (w.get("resolved_serial") or w.get("serial") or "").strip()
        if _serial_key(resolved) in sold_serials and web_status != "sold":
            sold_in_cc_active_on_web.append(w)
        else:
            remaining_web_only.append(w)

    # Remove items the website itself already marks sold (both sides agree).
    filtered_web_only = [
        w
        for w in remaining_web_only
        if (w.get("status") or "").strip().lower() != "sold"
    ]

    # Case B: Sold on website, still Inventory in CrossCut
    sold_on_web_active_in_cc = []
    filtered_inventory_and_web = []
    for w in inventory_and_web:
        web_status = (w.get("status") or "").strip().lower()
        if web_status == "sold":
            sold_on_web_active_in_cc.append(w)
        else:
            filtered_inventory_and_web.append(w)

    return (
        filtered_web_only,
        filtered_inventory_and_web,
        sold_in_cc_active_on_web,
        sold_on_web_active_in_cc,
    )


def _get_photo_checked_serials(
    inventory_only, inventory_and_web, alias_map, inventory_serials=None
):
    """
    Return a frozenset of inventory serials for which the 'Photo' checklist item
    is checked (is_completed=True).

    Works with:
      - inventory_only: list of Shed ORM objects
      - inventory_and_web: list of web dicts (serial/resolved_serial keys)
      - alias_map: {photo_serial: actual_inventory_serial}
    """
    # Collect all inventory serials from both lists
    all_serials = set()
    for shed in inventory_only:
        serial = getattr(shed, "serial", None)
        if serial:
            all_serials.add(_serial_key(serial))
    for w in inventory_and_web:
        # resolved_serial is set by annotate_aliases when an alias exists
        raw = (w.get("resolved_serial") or w.get("serial") or "").strip()
        resolved = _resolve_serial(raw, alias_map, inventory_serials)
        if resolved:
            all_serials.add(_serial_key(resolved))

    if not all_serials:
        return frozenset()

    # Look up real DB PKs for these serials
    shed_pk_to_serial = {
        row["pk"]: row["serial"]
        for row in Shed.objects.filter(serial__in=all_serials).values("pk", "serial")
    }
    if not shed_pk_to_serial:
        return frozenset()

    try:
        content_type = ContentType.objects.get_for_model(Shed)
        checked_pks = set(
            ChecklistItemState.objects.filter(
                template_item__label__iexact="photo",
                content_type=content_type,
                object_id__in=shed_pk_to_serial.keys(),
                is_completed=True,
            ).values_list("object_id", flat=True)
        )
    except (OperationalError, ProgrammingError):
        return frozenset()

    return frozenset(
        _serial_key(shed_pk_to_serial[pk])
        for pk in checked_pks
        if pk in shed_pk_to_serial
    )


def _load_serial_alias_map():
    try:
        return _normalize_alias_map(
            dict(
                SerialAlias.objects.filter(active=True).values_list(
                    "photo_serial", "actual_serial"
                )
            )
        )
    except (OperationalError, ProgrammingError):
        return {}


def _check_inventory_count(
    inventory_only,
    inventory_and_web,
    sold_on_web_active_in_cc,
    cc_total,
):
    """
    Verify that the categorized counts add up to CrossCut's total inventory.

    Inventory Only + Web & Inventory + Sold on Website/Active in CC should equal
    the number of sheds CrossCut (the DB) shows as inventory.  If they differ,
    create a system-wide warning notification.  Clear any stale mismatch
    notification when the counts agree.
    """
    from notifications.models import Notification
    from notifications.services import NotificationService

    category = "webtools_count_mismatch"

    inv_only_count = len(inventory_only)
    iaw_count = len(inventory_and_web)
    sowaic_count = len(sold_on_web_active_in_cc)
    local_count = inv_only_count + iaw_count + sowaic_count

    if local_count != cc_total:
        if not Notification.objects.filter(dismissed=False, category=category).exists():
            NotificationService.create(
                message=(
                    f"CrossCut inventory count mismatch: CrossCut shows {cc_total} shed(s) "
                    f"in inventory, but the categorized total is {local_count} "
                    f"(Inventory Only: {inv_only_count}, "
                    f"Web & Inventory: {iaw_count}, "
                    f"Sold on Web/Active in CC: {sowaic_count})."
                ),
                severity=Notification.Severity.WARNING,
                category=category,
            )
    else:
        NotificationService.dismiss_all(category=category)


def _build_shed_listing_comparison(
    *,
    website_data,
    inventory,
    alias_map,
    checklist_summary_by_serial=None,
):
    """
    Build the canonical shed-list comparison buckets used by all displays.

    Standard listings and clearance listings both count as website listings.
    Clearance matches are retained in ``clearance_matches`` for callers that
    want to display them specially, but they are also included in the canonical
    ``inventory_and_web`` bucket so no display can drop them accidentally.
    """
    checklist_summary_by_serial = checklist_summary_by_serial or {}
    inventory_serials = _inventory_serials(inventory)

    web_only, inventory_only, inventory_and_web = compare_shed_lists(
        web_list=website_data.get("standard", []),
        inventory_list=inventory,
        alias_map=alias_map,
    )
    clearance_matches, clearance_unmatched = _split_clearance_listings(
        website_data.get("clearance", []),
        inventory,
        alias_map,
    )
    inventory_only, _clearance_inventory_serials = (
        _remove_inventory_listed_on_clearance(
            inventory_only,
            clearance_matches,
            alias_map,
            inventory_serials,
        )
    )
    web_only = [*web_only, *clearance_unmatched]
    inventory_and_web = _dedupe_listings_by_resolved_serial(
        [*inventory_and_web, *clearance_matches],
        alias_map,
        inventory_serials,
    )

    inventory_and_web = _annotate_aliases(
        inventory_and_web, alias_map, inventory_serials
    )
    web_only = _annotate_aliases(web_only, alias_map, inventory_serials)
    inventory_and_web = _attach_checklist_summaries(
        inventory_and_web, alias_map, checklist_summary_by_serial, inventory_serials
    )

    web_only, inventory_and_web, sold_in_cc_active_on_web, sold_on_web_active_in_cc = (
        _split_sold_discrepancies(web_only, inventory_and_web)
    )
    photo_checked_serials = _get_photo_checked_serials(
        inventory_only, inventory_and_web, alias_map, inventory_serials
    )

    return {
        "web_only": web_only,
        "inventory_only": inventory_only,
        "inventory_and_web": inventory_and_web,
        "clearance_matches": clearance_matches,
        "clearance_unmatched": clearance_unmatched,
        "sold_in_cc_active_on_web": sold_in_cc_active_on_web,
        "sold_on_web_active_in_cc": sold_on_web_active_in_cc,
        "photo_checked_serials": photo_checked_serials,
    }


@cache_page(60 * 30)  # 30 minutes
@login_required
def webtools_index(request):
    # 1) Website data (from cache, populated by management command)
    website_data, fetched_at = get_listings()
    if not website_data:
        # Fallback: scrape in real-time if cache is empty.  Schedule the
        # "Refresh website listings" job to avoid blocking HTTP requests.
        logger.warning(
            "Website data cache empty, falling back to real-time scraping. "
            "Schedule the 'Refresh website listings' job to avoid this."
        )
        website_data = get_website_listings()
        fetched_at = datetime.now(timezone.utc)
        store_listings(website_data, fetched_at, timeout=60 * 5)  # 5 minutes

    # 2) Inventory from DB — evaluate queryset to a list once so we can use
    # len() for the integrity check and avoid re-querying for clearance serials.
    inventory = annotate_shed_checklist_summaries(list(get_inventory()))
    cc_total = len(inventory)
    checklist_summary_by_serial = {
        _serial_key(shed.serial): shed.checklist_summary
        for shed in inventory
        if isinstance(shed, Shed) and hasattr(shed, "checklist_summary")
    }

    # 3) Build alias map safely
    alias_map = _load_serial_alias_map()

    comparison = _build_shed_listing_comparison(
        website_data=website_data,
        inventory=inventory,
        alias_map=alias_map,
        checklist_summary_by_serial=checklist_summary_by_serial,
    )

    # Save website URLs to matched inventory sheds
    _save_website_urls(
        [
            *comparison["inventory_and_web"],
            *comparison["sold_on_web_active_in_cc"],
        ],
        alias_map,
    )
    _save_listing_prices_safely(website_data)

    sold_in_cc_active_on_web = _annotate_discrepancy_cards(
        comparison["sold_in_cc_active_on_web"],
        crosscut_status="Sold",
        email_subject="Shed to be marked sold on website",
        email_body=(
            "Hey, I noticed shed {serial} is not yet marked as sold on the website!"
        ),
    )
    sold_on_web_active_in_cc = _annotate_discrepancy_cards(
        comparison["sold_on_web_active_in_cc"],
        crosscut_status="Inventory",
        email_subject="Shed to be marked sold in CrossCut",
        email_body=(
            "Hey, I noticed shed {serial} is marked as {website_status} on the "
            "website but is still marked as {crosscut_status} in CrossCut!"
        ),
    )

    # -- Inventory count integrity check --
    _check_inventory_count(
        comparison["inventory_only"],
        comparison["inventory_and_web"],
        sold_on_web_active_in_cc,
        cc_total,
    )

    context = {
        "web_only": comparison["web_only"],
        "inventory_only": comparison["inventory_only"],
        "inventory_and_web": comparison["inventory_and_web"],
        "clearance_matches": comparison["clearance_matches"],
        "clearance_unmatched": comparison["clearance_unmatched"],
        "fetched_at": fetched_at,
        "photo_checked_serials": comparison["photo_checked_serials"],
        "sold_in_cc_active_on_web": sold_in_cc_active_on_web,
        "sold_on_web_active_in_cc": sold_on_web_active_in_cc,
    }
    return render(request, "webtools/webtools_index.html", context)


def _save_listing_prices_safely(website_data):
    """Store the latest website prices; a failure must not break the page."""
    try:
        save_shed_listing_prices(website_data)
    except Exception:
        logger.exception("Could not save website prices on sheds")


def _save_website_urls(matched_web_items, alias_map):
    """
    For each matched web item, save its website metadata to the corresponding
    inventory Shed.

    Only updates fields whose values have changed to avoid unnecessary DB writes.
    """
    for web_item in matched_web_items:
        web_serial = (web_item.get("serial") or "").strip()
        shed = (
            Shed.objects.filter(
                serial__iexact=web_serial,
                status=Shed.Status.INVENTORY,
            )
            .only("id", "website_url", "website_image_url")
            .first()
        )
        if not shed:
            inventory_serial = _resolve_serial(web_serial, alias_map)
            if not inventory_serial:
                continue
            shed = (
                Shed.objects.filter(
                    serial__iexact=inventory_serial,
                    status=Shed.Status.INVENTORY,
                )
                .only("id", "website_url", "website_image_url")
                .first()
            )
        if not shed:
            continue

        updates = {}
        url = web_item.get("url")
        if url and shed.website_url != url:
            updates["website_url"] = url

        image_url = web_item.get("img_link") or web_item.get("image")
        if image_url and shed.website_image_url != image_url:
            updates["website_image_url"] = image_url

        if updates:
            Shed.objects.filter(pk=shed.pk).update(**updates)


@login_required
def shed_calculations(request):
    """Keep the former Shed Calculator address working after its consolidation."""
    return redirect("pos:delivery_calculator")


@login_required
def webtools_comparison_pdf(request):
    """
    Generate a simple PDF of the web/inventory comparison lists.
    Sections: Web Only, Inventory Only, Web & Inventory.
    No images — just serial, size, colors, and general info.
    """
    website_data, fetched_at = get_listings()
    if not website_data:
        website_data = get_website_listings()
        fetched_at = None

    inventory = get_inventory()

    alias_map = _load_serial_alias_map()

    comparison = _build_shed_listing_comparison(
        website_data=website_data,
        inventory=inventory,
        alias_map=alias_map,
    )
    web_only = comparison["web_only"]
    inventory_only = comparison["inventory_only"]
    inventory_and_web = comparison["inventory_and_web"]
    sold_in_cc_active_on_web = comparison["sold_in_cc_active_on_web"]
    sold_on_web_active_in_cc = comparison["sold_on_web_active_in_cc"]
    photo_checked_serials = comparison["photo_checked_serials"]

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        spaceAfter=4,
        spaceBefore=12,
    )
    story = []

    # --- Title ---
    story.append(Paragraph("Web / Inventory Comparison Report", styles["Title"]))

    timestamp_str = (
        django_timezone.localtime(fetched_at).strftime("Data fetched: %Y-%m-%d %H:%M %Z")
        if fetched_at
        else f"Generated: {django_timezone.localtime():%Y-%m-%d %H:%M %Z}"
    )
    story.append(Paragraph(timestamp_str, styles["Normal"]))
    story.append(Spacer(1, 8 * mm))

    header_style = TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.lightgrey]),
        ]
    )

    # --- Section 1: Web Only ---
    story.append(Paragraph(f"🛒 Web Only ({len(web_only)})", section_style))
    if web_only:
        web_data = [["Serial", "Description / Title", "Status"]]
        for shed in web_only:
            serial = shed.get("serial") or ""
            desc = shed.get("description") or shed.get("title") or ""
            status = shed.get("status") or ""
            web_data.append([serial, desc, status])
        web_table = Table(web_data, colWidths=[60 * mm, None, 30 * mm], repeatRows=1)
        web_table.setStyle(header_style)
        story.append(web_table)
    else:
        story.append(Paragraph("No web-only sheds.", styles["Normal"]))

    story.append(Spacer(1, 6 * mm))

    # --- Section 2: Inventory Only ---
    story.append(Paragraph(f"📦 Inventory Only ({len(inventory_only)})", section_style))
    if inventory_only:
        inv_data = [
            ["Serial", "Size", "Style", "Siding", "Trim", "Roof", "Status", "Photo"]
        ]
        for shed in inventory_only:
            inv_data.append(
                [
                    shed.serial,
                    f"{shed.width}x{shed.length}",
                    shed.get_style_display(),
                    shed.get_siding_color_display(),
                    shed.get_trim_color_display(),
                    shed.get_roofing_color_display(),
                    shed.get_status_display(),
                    (
                        "\u2713"
                        if _serial_key(shed.serial) in photo_checked_serials
                        else ""
                    ),
                ]
            )
        inv_table = Table(
            inv_data,
            colWidths=[
                30 * mm,
                18 * mm,
                28 * mm,
                28 * mm,
                28 * mm,
                30 * mm,
                None,
                14 * mm,
            ],
            repeatRows=1,
        )
        inv_table.setStyle(header_style)
        story.append(inv_table)
    else:
        story.append(Paragraph("No inventory-only sheds.", styles["Normal"]))

    story.append(Spacer(1, 6 * mm))

    # --- Section 3: Web & Inventory ---
    story.append(
        Paragraph(f"🤝 Web & Inventory ({len(inventory_and_web)})", section_style)
    )
    if inventory_and_web:
        both_data = [["Serial", "Description / Title", "Status", "Photo"]]
        for shed in inventory_and_web:
            serial = shed.get("resolved_serial") or shed.get("serial") or ""
            desc = shed.get("description") or shed.get("title") or ""
            status = shed.get("status") or ""
            both_data.append(
                [
                    serial,
                    desc,
                    status,
                    "\u2713" if _serial_key(serial) in photo_checked_serials else "",
                ]
            )
        both_table = Table(
            both_data,
            colWidths=[40 * mm, None, 30 * mm, 14 * mm],
            repeatRows=1,
        )
        both_table.setStyle(header_style)
        story.append(both_table)
    else:
        story.append(Paragraph("No matched sheds.", styles["Normal"]))

    story.append(Spacer(1, 6 * mm))

    # --- Section 4: Sold in CrossCut, Active on Website ---
    story.append(
        Paragraph(
            f"⚠️ Sold in CC, Active on Website ({len(sold_in_cc_active_on_web)})",
            section_style,
        )
    )
    if sold_in_cc_active_on_web:
        cc_data = [["Serial", "Description / Title", "Website Status"]]
        for shed in sold_in_cc_active_on_web:
            serial = shed.get("resolved_serial") or shed.get("serial") or ""
            desc = shed.get("description") or shed.get("title") or ""
            status = shed.get("status") or ""
            cc_data.append([serial, desc, status])
        cc_table = Table(cc_data, colWidths=[60 * mm, None, 30 * mm], repeatRows=1)
        cc_table.setStyle(header_style)
        story.append(cc_table)
    else:
        story.append(Paragraph("No discrepancies found.", styles["Normal"]))

    story.append(Spacer(1, 6 * mm))

    # --- Section 5: Sold on Website, Active in CrossCut ---
    story.append(
        Paragraph(
            f"⚠️ Sold on Website, Active in CC ({len(sold_on_web_active_in_cc)})",
            section_style,
        )
    )
    if sold_on_web_active_in_cc:
        web_sold_data = [["Serial", "Description / Title", "Website Status"]]
        for shed in sold_on_web_active_in_cc:
            serial = shed.get("resolved_serial") or shed.get("serial") or ""
            desc = shed.get("description") or shed.get("title") or ""
            status = shed.get("status") or ""
            web_sold_data.append([serial, desc, status])
        web_sold_table = Table(
            web_sold_data, colWidths=[60 * mm, None, 30 * mm], repeatRows=1
        )
        web_sold_table.setStyle(header_style)
        story.append(web_sold_table)
    else:
        story.append(Paragraph("No discrepancies found.", styles["Normal"]))

    # --- Page numbers ---
    def draw_page_number(c, _doc):
        c.setFont("Helvetica", 9)
        c.drawRightString(190 * mm, 12 * mm, f"Page {c.getPageNumber()}")

    doc.build(story, onFirstPage=draw_page_number, onLaterPages=draw_page_number)
    buffer.seek(0)
    return HttpResponse(buffer, content_type="application/pdf")
