"""Public shed designer and quote submission email handling."""

import hashlib
import json
import logging
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import EmailValidator
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST

logger = logging.getLogger(__name__)

SALES_EMAIL = "marietta-sales@greenacres.info"
MAX_DESIGN_IMAGE_BYTES = 8 * 1024 * 1024
MAX_SUBMISSIONS_PER_HOUR = 5
DETAIL_ROW_LIMIT = 40
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@never_cache
@ensure_csrf_cookie
def designer(request):
    from webtools.models import DesignerColorCatalog

    palette = DesignerColorCatalog.objects.filter(pk=1).first()
    return render(
        request,
        "shed_designer/designer.html",
        {
            "designer_crosscut_access": (
                request.user.is_authenticated and request.user.groups.exists()
            ),
            "designer_color_catalog": palette.colors if palette else None,
        },
    )


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


def _client_ip(request):
    # NGINX sets X-Real-IP from $remote_addr. REMOTE_ADDR is the safe fallback.
    return request.META.get("HTTP_X_REAL_IP") or request.META.get(
        "REMOTE_ADDR", "unknown"
    )


def _validate_details(raw_details):
    try:
        details = json.loads(raw_details)
    except (TypeError, ValueError):
        raise ValueError("Design details are missing or invalid.")

    if not isinstance(details, list) or not 1 <= len(details) <= DETAIL_ROW_LIMIT:
        raise ValueError("Design details are missing or invalid.")

    clean_details = []
    for row in details:
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not all(isinstance(value, str) for value in row)
        ):
            raise ValueError("Design details are missing or invalid.")
        label, value = (part.strip() for part in row)
        if not label or len(label) > 80 or len(value) > 500:
            raise ValueError("Design details are too long.")
        clean_details.append((label, value))
    return clean_details


def _check_submission_rate(request):
    client_key = hashlib.sha256(_client_ip(request).encode("utf-8")).hexdigest()
    cache_key = f"shed-designer-email:{client_key}"
    submissions = cache.get(cache_key, 0)
    if submissions >= MAX_SUBMISSIONS_PER_HOUR:
        return False
    cache.set(cache_key, submissions + 1, timeout=60 * 60)
    return True


@never_cache
@require_POST
def submit_design(request):
    if request.content_type != "multipart/form-data":
        return _error("Submit the design using the provided form.", 415)

    action = request.POST.get("action", "").strip()
    if action not in {"save", "quote"}:
        return _error("Choose Save Design or Submit for Quote.", 400)

    # Honeypot for low-effort automated submissions.
    if request.POST.get("website", "").strip():
        return JsonResponse({"message": "Design received."})

    name = request.POST.get("name", "").strip()
    email = request.POST.get("email", "").strip()
    notes = request.POST.get("notes", "").strip()
    if len(name) > 120 or len(notes) > 2000:
        return _error("Please shorten the name or notes and try again.", 400)
    try:
        EmailValidator()(email)
    except ValidationError:
        return _error("Enter a valid email address.", 400)

    try:
        details = _validate_details(request.POST.get("details", ""))
    except ValueError as exc:
        return _error(str(exc), 400)

    image = request.FILES.get("image")
    if not image or image.content_type.lower() != "image/png":
        return _error("The design image is missing or invalid.", 400)
    if image.size > MAX_DESIGN_IMAGE_BYTES:
        return _error("The design image is too large. Please try again.", 413)
    image_data = image.read()
    if not image_data.startswith(PNG_SIGNATURE):
        return _error("The design image is not a valid PNG.", 400)

    if not _check_submission_rate(request):
        return _error("Too many submissions. Please try again later.", 429)

    context = {
        "action_label": "saved design" if action == "save" else "quote request",
        "customer_name": name,
        "customer_email": email,
        "details": details,
        "notes": notes,
    }
    subject = (
        "Shed designer: saved design"
        if action == "save"
        else "Shed designer: quote request"
    )
    recipients = [SALES_EMAIL]
    if action == "quote":
        recipients.append(email)

    text_lines = [
        f"Customer: {name or 'Not provided'}",
        f"Customer email: {email}",
        "",
        "Design details:",
        *(f"{label}: {value}" for label, value in details),
    ]
    if notes:
        text_lines.extend(("", "Notes for our team:", notes))
    text_lines.extend(("", "The shed design image is attached."))
    message = EmailMultiAlternatives(
        subject=subject,
        body="\n".join(text_lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
        reply_to=[email],
    )
    message.attach_alternative(
        render_to_string("emails/shed_designer_submission.html", context),
        "text/html",
    )
    message.attach("shed-design.png", image_data, "image/png")

    try:
        message.send(fail_silently=False)
    except Exception:
        logger.exception("Unable to send shed designer %s email", action)
        return _error("Email could not be sent right now. Please try again later.", 503)

    return JsonResponse(
        {
            "message": (
                "Your design was sent to Marietta Sales."
                if action == "save"
                else "Your quote request was sent to you and Marietta Sales."
            )
        }
    )


COLOR_PARTS = ("siding", "trim", "roof", "door", "shutter")


@login_required
@never_cache
@require_http_methods(["GET", "POST", "DELETE"])
def color_catalog(request):
    """Read the shared ordered palette; only staff can change it."""
    from webtools.models import DesignerColorCatalog

    if request.method == "GET":
        palette = DesignerColorCatalog.objects.filter(pk=1).first()
        return JsonResponse({"colors": palette.colors if palette else None})
    if not request.user.is_staff:
        return _error("Only staff can change the shared colors.", 403)
    if request.method == "DELETE":
        DesignerColorCatalog.objects.filter(pk=1).delete()
        return JsonResponse({"colors": None})
    if request.content_type != "application/json":
        return _error("Send a JSON color list.", 415)
    if len(request.body) > 100000:
        return _error("The color list is too large.", 413)
    try:
        colors = json.loads(request.body)
        if not isinstance(colors, list) or not 1 <= len(colors) <= 200:
            raise ValueError
        for color in colors:
            if not isinstance(color, dict):
                raise ValueError
            if (
                not isinstance(color.get("name"), str)
                or not 1 <= len(color["name"].strip()) <= 60
            ):
                raise ValueError
            if not isinstance(color.get("hex"), str) or not re.fullmatch(
                r"#[0-9a-fA-F]{6}", color["hex"]
            ):
                raise ValueError
            uses = color.get("use")
            if not isinstance(uses, dict) or any(
                uses.get(part) not in ("off", "all", "ned") for part in COLOR_PARTS
            ):
                raise ValueError
        colors = [
            {
                "name": c["name"].strip(),
                "hex": c["hex"].lower(),
                "use": {p: c["use"][p] for p in COLOR_PARTS},
            }
            for c in colors
        ]
    except (ValueError, TypeError, UnicodeDecodeError):
        return _error("Provide 1–200 valid colors with names and availability.", 400)
    DesignerColorCatalog.objects.update_or_create(pk=1, defaults={"colors": colors})
    return JsonResponse({"colors": colors})
