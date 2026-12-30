"""The email builder, the people it sends to, and Loading Brief settings."""

import json
import logging
from functools import wraps

from delivery.models import LoadingBriefSettings
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)
from inventory.models import NotificationDelivery, TruckLoadDriver
from stores.helpers import is_admin, is_management

from .compose import (
    ComposeError,
    Group,
    SectionSpec,
    TemplateSpec,
    file_names,
    own_address,
    plan,
    render_message,
    send_group,
    template_spec,
)
from .content import all_sources, get_source, unknown_fill_ins
from .email_models import EmailSection, EmailTemplate, Person, PersonCategory

logger = logging.getLogger(__name__)
MAX_SECTIONS = 30


def can_edit_emails(user):
    return user.is_superuser or is_management(user) or is_admin(user)


def editors_only(view):
    @login_required
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not can_edit_emails(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


# --- Emails ---


@editors_only
@require_GET
def emails(request):
    known = {source.event: source for source in all_sources()}
    rows = [
        {"email": item, "source": known.get(item.event_type)}
        for item in EmailTemplate.objects.prefetch_related("categories")
    ]
    return render(
        request,
        "notifications/emails.html",
        {
            "rows": rows,
            "sources": known.values(),
            "brief": LoadingBriefSettings.current(),
            "tab": "emails",
        },
    )


@editors_only
@require_POST
def email_create(request):
    name = request.POST.get("name", "").strip()[:120]
    try:
        source = get_source(request.POST.get("event", ""))
    except LookupError:
        source = None
    if not name or source is None:
        messages.error(request, "Name the email and choose when it is sent.")
        return redirect("notifications:emails")
    copied = EmailTemplate.objects.filter(
        pk=request.POST.get("copy") or 0, event_type=source.event
    ).first()
    with transaction.atomic():
        email = EmailTemplate.objects.create(
            name=name,
            event_type=source.event,
            subject=copied.subject if copied else source.label,
            updated_by=request.user,
        )
        if copied:
            email.categories.set(copied.categories.all())
            for row in copied.sections.prefetch_related("categories"):
                categories = list(row.categories.all())
                row.pk, row.template = None, email
                row.save()
                row.categories.set(categories)
    return redirect("notifications:email_edit", pk=email.pk)


@editors_only
@require_POST
def email_delete(request, pk):
    email = get_object_or_404(EmailTemplate, pk=pk)
    if email.enabled:
        messages.error(request, "Turn the email off before deleting it.")
        return redirect("notifications:email_edit", pk=pk)
    email.delete()
    messages.success(request, f"Deleted “{email.name}”. Sending history is kept.")
    return redirect("notifications:emails")


def _state(email):
    """What the builder page edits, and what it posts back."""
    return {
        "version": email.version,
        "name": email.name,
        "subject": email.subject,
        "enabled": email.enabled,
        "categories": [item.pk for item in email.categories.all()],
        "sections": [
            {
                "id": row.pk,
                "kind": row.kind,
                "part": row.part,
                "heading": row.heading,
                "text": row.text,
                "everyone": row.everyone,
                "categories": [item.pk for item in row.categories.all()],
            }
            for row in email.sections.prefetch_related("categories")
        ],
    }


@editors_only
@require_GET
def email_edit(request, pk):
    email = get_object_or_404(EmailTemplate, pk=pk)
    try:
        source = get_source(email.event_type)
    except LookupError:
        messages.error(request, "CrossCut no longer raises this event.")
        return redirect("notifications:emails")
    categories = PersonCategory.objects.all()
    people = {}
    for person in Person.objects.filter(active=True).exclude(email=""):
        for category in person.categories.all():
            people.setdefault(category.pk, []).append(person.name)
    return render(
        request,
        "notifications/email_edit.html",
        {
            "email": email,
            "source": source,
            "tab": "emails",
            "test_address": own_address(request.user),
            "builder": {
                "state": _state(email),
                "categories": [
                    {"id": c.pk, "name": c.name, "people": people.get(c.pk, [])}
                    for c in categories
                ],
                "fillIns": [
                    {"key": key, "label": item.label}
                    for key, item in source.fill_ins.items()
                ],
                "parts": [
                    {
                        "key": key,
                        "label": part.label,
                        "help": part.help,
                        "file": part.is_file,
                    }
                    for key, part in source.parts.items()
                ],
                "direct": source.direct_label,
                "urls": {
                    "save": reverse("notifications:email_save", args=[pk]),
                    "preview": reverse("notifications:email_preview", args=[pk]),
                },
            },
        },
    )


class BadEmail(Exception):
    def __init__(self, *problems):
        super().__init__(*problems)
        self.problems = list(problems)


def _posted(request, email):
    """The posted email, checked. Raises BadEmail with every problem found."""
    try:
        data = json.loads(request.body)
        rows = data["sections"]
        subject, name = str(data["subject"]).strip(), str(data["name"]).strip()
        audience = {int(value) for value in data["categories"]}
        sections = [
            SectionSpec(
                id=int(row.get("id") or -number),
                kind=str(row["kind"]),
                part=str(row.get("part") or ""),
                heading=str(row.get("heading") or "").strip(),
                text=str(row.get("text") or "").strip(),
                everyone=bool(row["everyone"]),
                categories=frozenset(int(value) for value in row["categories"]),
            )
            for number, row in enumerate(rows, 1)
        ]
        enabled = data.get("enabled") is True
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise BadEmail("The page sent something CrossCut could not read.") from error
    source, problems = get_source(email.event_type), []
    names = {item.pk: item for item in PersonCategory.objects.all()}
    if not name or len(name) > 120:
        problems.append("Name the email, in 120 characters or fewer.")
    if not subject or len(subject) > 200:
        problems.append("Write a subject, in 200 characters or fewer.")
    if len(sections) > MAX_SECTIONS:
        problems.append(f"Use {MAX_SECTIONS} sections or fewer.")
    if not audience <= set(names):
        problems.append("A category was deleted. Reload the page.")
    unknown = unknown_fill_ins(
        source, subject, *(text for s in sections for text in (s.heading, s.text))
    )
    if unknown:
        wrong = ", ".join("{{" + item + "}}" for item in unknown)
        problems.append(f"Not a fill-in for this email: {wrong}.")
    for number, section in enumerate(sections, 1):
        if section.kind == EmailSection.Kind.TEXT:
            if not section.text:
                problems.append(f"Section {number} has no text.")
        elif section.kind != EmailSection.Kind.PART or section.part not in source.parts:
            problems.append(f"Section {number} is not something this email can show.")
        if len(section.heading) > 120:
            problems.append(f"Section {number}: shorten the heading.")
        if not section.everyone and not section.categories:
            problems.append(f"Section {number}: choose who gets it.")
        elif not section.everyone and not section.categories <= audience:
            problems.append(
                f"Section {number} goes to a category this email does not go to."
            )
    if problems:
        raise BadEmail(*problems)
    spec = TemplateSpec(
        email.pk,
        name,
        email.event_type,
        subject,
        frozenset(audience),
        tuple(sections),
    )
    return spec, enabled, data.get("version"), names


def _cannot_enable(spec, names):
    if not spec.sections:
        return ["Add at least one section before turning this on."]
    source = spec.source
    if not spec.categories and not source.direct_label:
        return ["Choose who this email goes to before turning it on."]
    everyone = {names[pk].slug for pk in spec.categories}
    reach = [
        (
            s.part,
            everyone if s.everyone else {names[pk].slug for pk in s.categories},
            s.everyone,
        )
        for s in spec.sections
    ]
    return source.check(reach, everyone)


def _problems(error, status=422):
    return JsonResponse({"problems": error.problems}, status=status)


@editors_only
@require_POST
def email_save(request, pk):
    with transaction.atomic():
        email = get_object_or_404(EmailTemplate.objects.select_for_update(), pk=pk)
        try:
            spec, enabled, version, names = _posted(request, email)
            if enabled and (problems := _cannot_enable(spec, names)):
                raise BadEmail(*problems)
        except BadEmail as error:
            return _problems(error)
        if version != email.version:
            return _problems(
                BadEmail(
                    "Someone else saved this email after you opened it. "
                    "Reload the page to see their version."
                ),
                409,
            )
        email.name, email.subject, email.enabled = spec.name, spec.subject, enabled
        email.version += 1
        email.updated_by = request.user
        email.save()
        email.categories.set(spec.categories)
        # Sections keep their IDs, which the sending history refers to.
        existing = {row.pk: row for row in email.sections.all()}
        kept = set()
        for position, section in enumerate(spec.sections):
            row = existing.get(section.id) or EmailSection(template=email)
            row.position, row.kind, row.part = position, section.kind, section.part
            row.heading, row.everyone = section.heading, section.everyone
            row.text = section.text if section.kind == EmailSection.Kind.TEXT else ""
            row.save()
            row.categories.set([] if section.everyone else section.categories)
            kept.add(row.pk)
        email.sections.exclude(pk__in=kept).delete()
    return JsonResponse({"state": _state(EmailTemplate.objects.get(pk=pk))})


def _sample(source):
    data = source.sample()
    if data is None:
        raise BadEmail("CrossCut has nothing to preview this with yet.")
    return data


@editors_only
@require_POST
def email_preview(request, pk):
    """The unsaved email as one category would get it. Sends nothing."""
    email = get_object_or_404(EmailTemplate, pk=pk)
    try:
        spec, *_ = _posted(request, email)
        data = _sample(spec.source)
        viewer = request.GET.get("as", "")
        ids = {int(viewer)} if viewer.isdigit() else set()
        sections = tuple(s for s in spec.sections if s.reaches(ids))
        message = render_message(spec, sections, data, attach=False)
        files = file_names(Group(spec, sections), data)
    except BadEmail as error:
        return _problems(error)
    except ComposeError as error:
        return _problems(BadEmail(str(error)))
    return JsonResponse(
        {
            "subject": message.subject,
            "html": message.html_body,
            "files": files,
            "empty": not sections,
        }
    )


@editors_only
@require_POST
def email_test(request, pk):
    """Send each version of the saved email to the person who pressed the button."""
    email = get_object_or_404(EmailTemplate, pk=pk)
    back = redirect("notifications:email_edit", pk=pk)
    address = own_address(request.user)
    if not address:
        messages.error(request, "Your account has no email address to test with.")
        return back
    spec, sent, cache = template_spec(email), 0, {}
    try:
        data = _sample(spec.source)
        groups = plan([spec], data)
        ready = [
            (group, render_message(spec, group.sections, data, cache=cache))
            for group in groups
        ]
    except BadEmail as error:
        messages.error(request, error.problems[0])
        return back
    except Exception as error:
        logger.exception("Test of email %s could not be made", pk)
        messages.error(
            request, f"The test could not be made, so nothing went out. {error}"
        )
        return back
    if not ready:
        messages.error(request, "No one would get this email yet, so there is no test.")
        return back
    stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    for number, (group, message) in enumerate(ready, 1):
        people = ", ".join(person.name or person.email for person in group.recipients)
        test = type(message)(
            subject=f"TEST: {message.subject}",
            body=f"TEST for {people}. Nothing was ordered or sent to them.\n\n{message.body}",
            html_body=message.html_body,
            attachments=message.attachments,
        )
        result = send_group(
            Group(spec, group.sections, [type(group.recipients[0])(address)]),
            test,
            event_type=email.event_type,
            event_key=f"email_test:{pk}:{stamp}:{number}",
            slug="email-test",
            actor=request.user,
            audit={"test": True},
        )
        if not result.accepted:
            messages.error(request, result.message)
            return back
        sent += 1
    messages.success(
        request, f"Sent {sent} test email{'s' if sent != 1 else ''} to {address}."
    )
    return back


# --- People ---


class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = ("name", "email", "categories", "driver", "active")
        widgets = {"categories": forms.CheckboxSelectMultiple}
        labels = {"driver": "Truck driver", "active": "Can be emailed"}
        help_texts = {
            "driver": "Pick their name if they haul loads.",
            "active": "",
            "categories": "Leave all of these clear for someone who only gets one-off emails.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["driver"].queryset = TruckLoadDriver.objects.order_by(
            "-active", "display_name"
        )
        for name in ("name", "email"):
            self.fields[name].widget.attrs["class"] = "form-control"
        self.fields["driver"].widget.attrs["class"] = "form-select"


@editors_only
@require_GET
def people(request):
    rows = Person.objects.prefetch_related("categories").select_related("driver")
    chosen = request.GET.get("category", "")
    if chosen == "none":
        rows = rows.filter(categories=None)
    elif chosen.isdigit():
        rows = rows.filter(categories=int(chosen))
    return render(
        request,
        "notifications/people.html",
        {
            "people": rows,
            "categories": PersonCategory.objects.annotate(count=Count("people")),
            "unsorted": Person.objects.filter(categories=None).count(),
            "chosen": chosen,
            "tab": "people",
        },
    )


@editors_only
@require_http_methods(["GET", "POST"])
def person_edit(request, pk=None):
    person = get_object_or_404(Person, pk=pk) if pk else None
    initial = {}
    driver = request.GET.get("driver", "")
    if person is None and driver.isdigit():
        found = TruckLoadDriver.objects.filter(pk=driver).first()
        if found:
            existing = Person.objects.filter(driver=found).first()
            if existing:
                return redirect("notifications:person_edit", pk=existing.pk)
            initial = {"driver": found, "name": found.display_name}
    form = PersonForm(request.POST or None, instance=person, initial=initial)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved.name}.")
        return redirect("notifications:people")
    return render(
        request,
        "notifications/person_edit.html",
        {"form": form, "person": person, "tab": "people"},
        status=422 if form.errors else 200,
    )


@editors_only
@require_POST
def category_create(request):
    name = " ".join(request.POST.get("name", "").split())[:80]
    slug = slugify(name)[:80]
    if not slug:
        messages.error(request, "Type a name for the category.")
    elif PersonCategory.objects.filter(slug=slug).exists():
        messages.error(request, f"There is already a category like “{name}”.")
    else:
        PersonCategory.objects.create(name=name, slug=slug)
        messages.success(request, f"Added {name}.")
    return redirect("notifications:people")


# --- Loading Brief settings ---


class BriefSettingsForm(forms.ModelForm):
    days_before = forms.IntegerField(
        min_value=0,
        max_value=14,
        label="Days before pickup",
        widget=forms.NumberInput(
            attrs={"class": "form-control", "style": "width:6rem"}
        ),
    )

    class Meta:
        model = LoadingBriefSettings
        fields = ("mode", "days_before")
        widgets = {"mode": forms.RadioSelect}


@editors_only
@require_http_methods(["GET", "POST"])
def brief_settings(request):
    form = BriefSettingsForm(
        request.POST or None, instance=LoadingBriefSettings.current()
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.updated_by = request.user
        saved.save()
        messages.success(request, "Loading Brief settings saved.")
        return redirect("notifications:brief_settings")
    return render(
        request,
        "notifications/brief_settings.html",
        {
            "form": form,
            "email_on": EmailTemplate.objects.filter(
                event_type=NotificationDelivery.EventType.LOADING_BRIEF, enabled=True
            ).exists(),
            "tab": "brief",
        },
        status=422 if form.errors else 200,
    )
