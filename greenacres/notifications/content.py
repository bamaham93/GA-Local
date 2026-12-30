"""What each event can put in an email built by staff.

A **fill-in** is a short value for a text section, written ``{{load_number}}``. A
**part** is a block of details or a file that CrossCut makes. Both are defined in code
beside their event, so an email can only show what its event offers.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .events import Attachment

TOKEN = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


@dataclass(frozen=True)
class Rows:
    """A block of details: a title and lines for each item."""

    items: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class FillIn:
    label: str
    value: Callable[[dict], Any]


@dataclass(frozen=True)
class Part:
    label: str
    help: str
    # A block returns Rows. A file returns an Attachment.
    render: Callable[[dict], Rows | Attachment]
    filename: Callable[[dict], str] | None = None
    # Text that must accompany this file, whatever sections the email has.
    notice: Callable[[dict], str] | None = None

    @property
    def is_file(self):
        return self.filename is not None


@dataclass(frozen=True)
class EmailSource:
    event: str
    label: str
    description: str
    fill_ins: dict[str, FillIn]
    parts: dict[str, Part]
    # Real data to preview with, or None when there is none yet.
    sample: Callable[[], dict | None]
    subject_prefix: Callable[[dict], str] = lambda data: ""
    # People this event brings with it, such as the load's driver.
    direct: Callable[[dict], list] = lambda data: []
    direct_label: str = ""
    # Checks before the email is turned on. Each section is (part, slugs, everyone). Returns problems in plain words.
    check: Callable[[list, set], list[str]] = field(default=lambda sections, slugs: [])


_SOURCES: dict[str, EmailSource] = {}


def register_source(source: EmailSource) -> EmailSource:
    if _SOURCES.setdefault(source.event, source) is not source:
        raise ValueError(f"Email content for {source.event} is already registered.")
    return source


def get_source(event: str) -> EmailSource:
    try:
        return _SOURCES[event]
    except KeyError:
        raise LookupError(f"No email content is registered for {event!r}.") from None


def all_sources() -> list[EmailSource]:
    return sorted(_SOURCES.values(), key=lambda source: source.label)


def unknown_fill_ins(source: EmailSource, *texts: str) -> list[str]:
    found = [name for text in texts for name in TOKEN.findall(text or "")]
    return sorted({name for name in found if name not in source.fill_ins})


def fill(source: EmailSource, text: str, data: dict) -> str:
    def value(match):
        item = source.fill_ins.get(match.group(1))
        return "" if item is None else str(item.value(data) or "")

    return TOKEN.sub(value, text or "")
