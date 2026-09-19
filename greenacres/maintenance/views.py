from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from maintenance.forms import ManagementDatabaseBackupForm
from maintenance.services import send_sqlite_backup_email
from stores.decorators import management_required


@management_required
@require_POST
def email_database_backup(request):
    """Send a database backup on demand from the management dashboard.

    The configured backup address always receives a copy; the form only adds
    an optional second recipient. Restricted to the Management group by
    ``@management_required`` -- a plain login is not enough.
    """
    dashboard_url = reverse("management:dashboard")

    configured_recipient = getattr(settings, "BACKUP_EMAIL_RECIPIENT", "").strip()
    if not configured_recipient:
        messages.error(
            request,
            "No backup address is configured, so there is nowhere to send the "
            "backup. Set BACKUP_EMAIL_RECIPIENT in the server environment.",
        )
        return redirect(dashboard_url)

    form = ManagementDatabaseBackupForm(request.POST)
    if not form.is_valid():
        messages.error(
            request,
            "That does not look like a valid email address, so no backup was "
            "sent. Check the address and try again.",
        )
        return redirect(dashboard_url)

    additional = form.cleaned_data["additional_recipient"]
    recipients = [configured_recipient]
    if additional:
        recipients.append(additional)

    try:
        accepted, _sent_count, error_message, metadata = send_sqlite_backup_email(
            actor=request.user,
            recipient=recipients,
        )
    except Exception as exc:  # pragma: no cover - defensive, mirrors admin view
        accepted = False
        error_message = str(exc)
        metadata = {}

    if accepted:
        messages.success(
            request,
            "Database backup emailed to "
            f"{', '.join(recipients)} ({metadata['size_bytes']} bytes).",
        )
    else:
        messages.error(request, f"Database backup email failed: {error_message}")

    return redirect(dashboard_url)
