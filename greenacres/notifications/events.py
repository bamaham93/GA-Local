"""Code-defined notification events and the messages they can produce.

Three separate ideas (issue #590):

- an **event** is a business fact with a stable occurrence key. A repeat of the
  same key is the same fact, never a request to send again.
- a **template** turns one event into one message for one audience. It declares
  which fields it uses, so a rule cannot expose another audience's data.
- a **rule** (``notifications.models.NotificationRule``) is configuration: which
  event, which template, which recipient list, and whether it is turned on.

Apps register their own events in ``<app>/notification_events.py``. Nothing here
knows about sheds.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class InlineImage:
    """A picture shown in the HTML as ``cid:<cid>`` and also attached as a file."""

    cid: str
    filename: str
    content: bytes
    subtype: str = "png"


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    mimetype: str


@dataclass(frozen=True)
class RenderedMessage:
    subject: str
    body: str
    html_body: str = ""
    images: tuple[InlineImage, ...] = ()
    attachments: tuple[Attachment, ...] = ()


@dataclass(frozen=True)
class MessageTemplate:
    key: str
    label: str
    audience: str
    render: Callable[[Event], RenderedMessage]
    fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class EventDefinition:
    key: str
    label: str
    description: str
    log_label: str
    templates: Mapping[str, MessageTemplate]
    # Shown to the person who triggered the event, for example "sold-shed".
    noun: str = "notification"


@dataclass(frozen=True)
class Event:
    """One occurrence. ``key`` identifies the occurrence, not a status value."""

    type: str
    key: str
    actor: Any = None
    data: Mapping[str, Any] = field(default_factory=dict)
    # Plain JSON kept with the SMTP attempt. Never put credentials here.
    audit: Mapping[str, Any] = field(default_factory=dict)


_REGISTRY: dict[str, EventDefinition] = {}


def register(definition: EventDefinition) -> EventDefinition:
    """An event without templates is sent only by emails staff build."""
    if definition.key in _REGISTRY and _REGISTRY[definition.key] is not definition:
        raise ValueError(f"Event {definition.key} is already registered.")
    _REGISTRY[definition.key] = definition
    return definition


def get_event(key: str) -> EventDefinition:
    try:
        return _REGISTRY[key]
    except KeyError:
        raise LookupError(f"No notification event is registered as {key!r}.") from None


def event_choices() -> list[tuple[str, str]]:
    """Events a rule can use."""
    return sorted(
        (item.key, item.label) for item in _REGISTRY.values() if item.templates
    )


def template_choices() -> list[tuple[str, str]]:
    return sorted(
        (template.key, f"{definition.label}: {template.label}")
        for definition in _REGISTRY.values()
        for template in definition.templates.values()
    )
