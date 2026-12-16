"""The digest's sections, in the order they appear in the email.

Recipients pick from these in the admin.  Adding a section means adding its
key here and a builder in ``digest.build``; no migration is needed, because a
recipient's choices are stored as a list of keys.

``per_store`` sections are repeated under a header for each store the
recipient gets.  The others appear once and show only the recipient's stores
where they are store-specific.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    key: str
    label: str
    per_store: bool


SECTIONS: tuple[Section, ...] = (
    Section("bottom_line", "Bottom line", per_store=True),
    Section("pipeline", "Pipeline", per_store=True),
    Section("sheds_sold", "Sheds sold", per_store=True),
    Section("set_tags_sold", "Furniture and Set Tags sold", per_store=False),
    Section("price_changes", "Website price changes", per_store=False),
    Section("website_mismatches", "Website mismatches", per_store=False),
)

SECTIONS_BY_KEY = {section.key: section for section in SECTIONS}
SECTION_CHOICES = [(section.key, section.label) for section in SECTIONS]
ALL_SECTION_KEYS = [section.key for section in SECTIONS]


def default_sections() -> list[str]:
    return list(ALL_SECTION_KEYS)
