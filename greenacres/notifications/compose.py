"""Work out who gets which sections, and make one message for each distinct result.

People whose sections are identical share one email and can see each other. Anyone with
different sections gets a separate one, so nobody receives, or learns of, another
group's content.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.template.loader import render_to_string

from .content import EmailSource, fill, get_source
from .dispatch import DispatchResult, deliver
from .email_models import EmailSection, EmailTemplate, Person
from .events import Event, RenderedMessage

logger = logging.getLogger(__name__)
MAX_KEY = 255  # NotificationDelivery.rule_key


class ComposeError(Exception):
    """Shown to staff. Nothing was sent."""


@dataclass(frozen=True)
class SectionSpec:
    id: int
    kind: str
    part: str = ""
    heading: str = ""
    text: str = ""
    everyone: bool = True
    categories: frozenset[int] = frozenset()

    def reaches(self, category_ids) -> bool:
        return self.everyone or bool(self.categories & set(category_ids))


@dataclass(frozen=True)
class TemplateSpec:
    id: int
    name: str
    event: str
    subject: str
    categories: frozenset[int]
    sections: tuple[SectionSpec, ...]

    @property
    def source(self) -> EmailSource:
        return get_source(self.event)


@dataclass(frozen=True)
class Recipient:
    email: str
    name: str = ""
    categories: frozenset[str] = frozenset()  # slugs
    one_off: bool = False


@dataclass
class Group:
    """People who receive exactly the same email."""

    template: TemplateSpec
    sections: tuple[SectionSpec, ...]
    recipients: list[Recipient] = field(default_factory=list)

    @property
    def key(self) -> str:
        ids = ".".join(str(section.id) for section in self.sections)
        return f"{self.template.id}:{ids}"

    @property
    def emails(self) -> list[str]:
        return [person.email for person in self.recipients]

    def has_part(self, part) -> bool:
        return any(section.part == part for section in self.sections)

    def includes(self, slug) -> bool:
        return any(slug in person.categories for person in self.recipients)


@dataclass(frozen=True)
class OneOff:
    """Someone added to a single send, and the sections picked for them."""

    email: str
    name: str
    sections: frozenset[int]


@dataclass(frozen=True)
class Route:
    """What ``deliver`` needs from a rule: a name for the history, and addresses."""

    slug: str
    emails: tuple[str, ...]
    template_key: str = ""

    def recipients(self):
        return list(self.emails)


def template_spec(template: EmailTemplate) -> TemplateSpec:
    return TemplateSpec(
        id=template.pk,
        name=template.name,
        event=template.event_type,
        subject=template.subject,
        categories=frozenset(item.pk for item in template.categories.all()),
        sections=tuple(
            SectionSpec(
                id=row.pk,
                kind=row.kind,
                part=row.part,
                heading=row.heading,
                text=row.text,
                everyone=row.everyone,
                categories=frozenset(item.pk for item in row.categories.all()),
            )
            for row in template.sections.all()
        ),
    )


def enabled_templates(event_type: str) -> list[TemplateSpec]:
    rows = EmailTemplate.objects.filter(
        event_type=event_type, enabled=True
    ).prefetch_related("categories", "sections__categories")
    return [template_spec(row) for row in rows]


def groups_for(template, data, *, skip=(), one_offs=()) -> list[Group]:
    """One group for each distinct set of sections someone should receive."""
    skipped = {address.lower() for address in skip}
    chosen: dict[str, tuple[Recipient, set[int]]] = {}

    def add(recipient, section_ids):
        key = recipient.email.lower()
        if not section_ids:
            return
        if key in chosen:  # the same person twice gets everything once
            known, ids = chosen[key]
            chosen[key] = (known, ids | set(section_ids))
        else:
            chosen[key] = (recipient, set(section_ids))

    people = list(
        Person.objects.filter(active=True, categories__in=template.categories)
        .exclude(email="")
        .distinct()
        .prefetch_related("categories")
    )
    for person in people:
        if person.email.lower() in skipped:
            continue
        # Only the categories this email goes to count.
        mine = [c for c in person.categories.all() if c.pk in template.categories]
        ids = [s.id for s in template.sections if s.reaches({c.pk for c in mine})]
        slugs = frozenset(c.slug for c in mine)
        add(Recipient(person.email, person.name, slugs), ids)
    for person in template.source.direct(data):
        if person.active and person.email and person.email.lower() not in skipped:
            ids = [s.id for s in template.sections if s.everyone]
            add(Recipient(person.email, person.name), ids)
    known = {section.id for section in template.sections}
    for extra in one_offs:
        add(
            Recipient(extra.email, extra.name, one_off=True),
            set(extra.sections) & known,
        )

    groups: dict[tuple, Group] = {}
    for recipient, ids in chosen.values():
        sections = tuple(s for s in template.sections if s.id in ids)
        key = tuple(s.id for s in sections)
        groups.setdefault(key, Group(template, sections)).recipients.append(recipient)
    return list(groups.values())


def _lines(rows):
    out = []
    for title, details in rows.items:
        out.append(f"- {title}")
        out += [f"  {line}" for line in details]
    return "\n".join(out)


def render_message(template, sections, data, *, attach=True, cache=None):
    """The email for people who get ``sections``. Same function for preview and send."""
    source, cache = template.source, {} if cache is None else cache
    blocks, files, names, text = [], [], [], []

    def show(body="", heading="", rows=None, strong=False):
        if not (body or (rows and rows.items)):
            return
        blocks.append(
            {"heading": heading, "text": body, "rows": rows, "strong": strong}
        )
        text.append("\n".join(part for part in (heading, body or _lines(rows)) if part))

    parts = {s.part: source.parts[s.part] for s in sections if s.part in source.parts}
    for part in parts.values():
        if part.notice:
            show(part.notice(data), strong=True)
    for section in sections:
        heading = fill(source, section.heading, data).strip()
        if section.kind == EmailSection.Kind.TEXT:
            show(fill(source, section.text, data).strip(), heading)
            continue
        part = parts.get(section.part)
        if part is None:  # the code no longer offers it
            raise ComposeError(
                f"“{template.name}” uses a section CrossCut no longer has. Edit the email."
            )
        if part.is_file:
            name = part.filename(data)
            if name in names:
                continue
            names.append(name)
            if attach:
                if section.part not in cache:
                    cache[section.part] = part.render(data)
                files.append(cache[section.part])
        else:
            show("", heading or part.label, part.render(data))
    prefix = source.subject_prefix(data)
    # A header cannot hold a line break.
    subject = " ".join(f"{prefix}{fill(source, template.subject, data)}".split())
    if names:
        text.append("Attached: " + ", ".join(names))
    return RenderedMessage(
        subject=subject,
        body="\n\n".join(text) + "\n",
        html_body=render_to_string(
            "notifications/built_email.html",
            {"subject": subject, "blocks": blocks, "files": names},
        ),
        attachments=tuple(files),
    )


def file_names(group, data):
    parts = group.template.source.parts
    names = [
        parts[s.part].filename(data)
        for s in group.sections
        if s.part in parts and parts[s.part].is_file
    ]
    return list(dict.fromkeys(names))


def plan(templates, data, *, skip=(), one_offs=()):
    return [
        group
        for template in templates
        for group in groups_for(template, data, skip=skip, one_offs=one_offs)
    ]


def fingerprint(templates, data, *state) -> str:
    """Changes when the people, wording or facts on the page change."""
    facts = [str(item) for item in state]
    for group in plan(templates, data):
        message = render_message(group.template, group.sections, data, attach=False)
        facts += [group.key, sorted(group.emails), message.subject, message.body]
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def rule_key(prefix, group) -> str:
    key = f"{prefix}:{group.key}"
    if len(key) <= MAX_KEY:
        return key
    return f"{prefix}:{hashlib.sha256(group.key.encode()).hexdigest()[:24]}"


def send_group(group, message, *, event_type, event_key, slug, actor, audit):
    """One email. A failure is returned, never raised."""
    event = Event(type=event_type, key=event_key, actor=actor, audit=audit)
    try:
        return deliver(event, Route(slug, tuple(group.emails)), message=message)
    except Exception as error:
        logger.exception("Email %s failed for %s", slug, event_key)
        return DispatchResult(
            slug, "failed", targets=group.emails, message=str(error)[:500]
        )


def send_for_event(event: Event, *, prefix: str) -> list[DispatchResult]:
    """Send every built email that is turned on for an event nobody reviews first."""
    results = []
    for template in enabled_templates(event.type):
        try:
            groups, cache = groups_for(template, event.data), {}
            messages = [
                render_message(template, group.sections, event.data, cache=cache)
                for group in groups
            ]
        except Exception as error:  # a sale must not fail because of an email
            logger.exception("Email %s could not be made", template.name)
            message = f"“{template.name}” could not be made: {error}"
            results.append(DispatchResult(prefix, "failed", message=message[:500]))
            continue
        for group, message in zip(groups, messages):
            results.append(
                send_group(
                    group,
                    message,
                    event_type=event.type,
                    event_key=event.key,
                    slug=rule_key(prefix, group),
                    actor=event.actor,
                    audit=event.audit,
                )
            )
    return results


def parse_one_offs(post) -> list[OneOff]:
    """Rows named ``extra-<n>-who`` and ``extra-<n>-section``."""
    found = []
    for number in range(20):
        who = post.get(f"extra-{number}-who", "").strip()
        if not who:
            continue
        name, address = "", who
        if who.endswith(">") and "<" in who:
            name, address = who[:-1].rsplit("<", 1)
        elif "@" not in who:
            matches = list(
                Person.objects.filter(name__iexact=who, active=True).exclude(email="")
            )
            if len(matches) != 1:
                raise ComposeError(f"Pick “{who}” from the list, or type an address.")
            name, address = matches[0].name, matches[0].email
        address = address.strip()
        try:
            validate_email(address)
        except ValidationError:
            raise ComposeError(f"“{address}” is not an email address.") from None
        picked = post.getlist(f"extra-{number}-section")
        ids = frozenset(int(value) for value in picked if value.isdigit())
        if not ids:
            raise ComposeError(f"Choose what {name.strip() or address} should get.")
        found.append(OneOff(address, name.strip(), ids))
    return found


def own_address(user) -> str:
    credential = getattr(user, "email_credential", None)
    return (user.email or getattr(credential, "sender_email", "") or "").strip()


def panel(templates, data) -> dict:
    """What the shared "who gets what" part of a send page needs."""
    groups = []
    for group in plan(templates, data):
        message = render_message(group.template, group.sections, data, attach=False)
        groups.append(
            {
                "group": group,
                "message": message,
                "files": file_names(group, data),
                "html": message.html_body,
            }
        )
    sections = []
    for template in templates:
        for section in template.sections:
            part = template.source.parts.get(section.part)
            label = part.label if part else section.heading or section.text
            sections.append(
                {
                    "id": section.id,
                    "label": label if len(label) < 70 else label[:67] + "…",
                    "is_file": bool(part and part.is_file),
                    "everyone": section.everyone,
                }
            )
    return {
        "groups": groups,
        "sections": sections,
        "people": Person.objects.filter(active=True).exclude(email=""),
    }
