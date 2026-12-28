"""Shed choices define palette identities; database settings define previews and order."""

import re

from django.db import transaction

PART_FIELDS = {
    "siding": "siding_color",
    "trim": "trim_color",
    "roof": "roofing_color",
    "door": "door_color",
    "shutter": "shutter_color",
}
HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")

# Green Acres material/type assignments; these are persisted with each color.
VINYL_COLOR_IDS = frozenset({
    "Khaki", "Clay", "SStne", "aivory", "pwheat", "clinen", "slate",
    "hgray", "Whi", "sblue", "sgreen",
})
PAINT_COLOR_IDS = frozenset({
    "IrOre", "BuSla", "BRed", "Blue", "Brown", "Avoc", "BSkin", "TGree", "Clay",
    "LGray", "SStne", "DGray", "NWhi", "Black", "Whi",
})
SHINGLE_ROOF_IDS = frozenset({
    "DBla", "CGray", "DGray", "Gree", "WWood", "DBro", "Cedar",
})
SIDING_MATERIALS = frozenset({"vinyl", "paint"})
ROOF_TYPES = frozenset({"shingles", "metal"})


def chosen_color(config, part):
    """A design's color ID or custom hex shade for a part, or "" when none is chosen."""
    colors = config.get("colors") or {}
    value = colors.get(part) or ""
    if value == "match":
        value = (
            colors.get("trim" if config.get("trimLevel") == "newengland" else "siding")
            or ""
        )
    return value


def crosscut_color(config, part):
    """Shed color code for a Designer color, or "" when none is chosen.

    A shade picked with the Custom swatch is a bare hex value. CrossCut records
    it as Custom; the exact shade stays in the saved Designer configuration.
    """
    value = chosen_color(config, part)
    if HEX.fullmatch(value):
        return "custom"
    return value.partition(":")[2]


def color_definitions():
    from inventory.models import Shed

    colors = {}
    for part, field in PART_FIELDS.items():
        group = "roof" if part == "roof" else "paint"
        for value, label in Shed._meta.get_field(field).flatchoices:
            if not value:
                continue
            key = f"{group}:{value}"
            if group == "paint":
                siding_materials = [
                    material for material, values in (
                        ("vinyl", VINYL_COLOR_IDS), ("paint", PAINT_COLOR_IDS)
                    ) if value in values
                ]
                roof_types = []
            else:
                siding_materials = []
                roof_types = ["shingles" if value in SHINGLE_ROOF_IDS else "metal"]
            row = colors.setdefault(
                key,
                {
                    "id": key,
                    "name": str(label).strip(),
                    "hex": None,
                    "use": dict.fromkeys(PART_FIELDS, "off"),
                    "siding_materials": siding_materials,
                    "roof_types": roof_types,
                },
            )
            row["use"][part] = "all"
    for row in colors.values():
        row["parts"] = [p for p, allowed in row["use"].items() if allowed != "off"]
    return colors


def _identities(row, definitions):
    if row.get("id") in definitions:
        return [row["id"]]
    if row.get("id"):
        return []
    name = str(row.get("name", "")).strip().casefold()
    uses = row.get("use") or {}
    return [
        key
        for key, definition in definitions.items()
        if name == definition["name"].casefold()
        and any(
            definition["use"][p] != "off" and uses.get(p) in ("all", "ned")
            for p in PART_FIELDS
        )
    ]


def _settings(definition, saved):
    result = {**definition, "use": dict(definition["use"])}
    value = saved.get("hex")
    if isinstance(value, str) and HEX.fullmatch(value):
        result["hex"] = value.lower()
    uses = saved.get("use")
    if isinstance(uses, dict):
        for part, allowed in definition["use"].items():
            if allowed != "off" and uses.get(part) in ("all", "ned", "off"):
                result["use"][part] = uses[part]
    for field, allowed in (
        ("siding_materials", SIDING_MATERIALS),
        ("roof_types", ROOF_TYPES),
    ):
        values = saved.get(field)
        if isinstance(values, list) and all(
            isinstance(value, str) and value in allowed for value in values
        ):
            result[field] = list(dict.fromkeys(values))
    return result


def resolve_catalog(saved, definitions=None):
    definitions = color_definitions() if definitions is None else definitions
    entries, order = {}, []
    # Explicit model IDs take precedence over legacy names, regardless of stored order.
    for row in saved:
        if isinstance(row, dict) and row.get("id") in definitions:
            entries[row["id"]] = row
    for row in saved:
        if not isinstance(row, dict):
            continue
        for key in _identities(row, definitions):
            entries.setdefault(key, row)
            if key not in order:
                order.append(key)
    order.extend(key for key in definitions if key not in order)
    return [_settings(definitions[key], entries.get(key, {})) for key in order]


def palette_payload(palette=None, *, include_legacy=False):
    from webtools.models import DesignerColorCatalog

    if palette is None:
        palette = DesignerColorCatalog.objects.filter(pk=1).first()
    saved = palette.colors if palette else []
    result = {
        "colors": resolve_catalog(saved),
        "revision": palette.updated_at.isoformat() if palette else None,
    }
    if include_legacy:
        result["legacy_colors"] = [
            c for c in saved if isinstance(c, dict) and not c.get("id")
        ]
    return result


class PaletteConflict(ValueError):
    pass


def save_palette(payload):
    """Merge settings under stable model IDs without replacing omitted or retired data."""
    from webtools.models import DesignerColorCatalog

    if not isinstance(payload, dict):
        raise ValueError("Refresh the designer before saving colors.")
    recovery = "legacy" in payload
    rows = payload.get("legacy" if recovery else "colors")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("Provide 1–200 color entries.")
    definitions = color_definitions()
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid color entry.")
        value = row.get("hex")
        if value is not None and (
            not isinstance(value, str) or not HEX.fullmatch(value)
        ):
            raise ValueError("Use a six-digit hex preview value.")
        uses = row.get("use")
        if not isinstance(uses, dict) or any(
            uses.get(p) not in ("all", "ned", "off") for p in PART_FIELDS
        ):
            raise ValueError("Invalid color availability.")
        if recovery:
            if (
                not isinstance(row.get("name"), str)
                or not 1 <= len(row["name"].strip()) <= 60
            ):
                raise ValueError("Invalid saved color name.")
        else:
            key = row.get("id")
            if key not in definitions or key in seen:
                raise ValueError(
                    "Choose colors from the Shed model; refresh the designer."
                )
            seen.add(key)
            for field, allowed in (
                ("siding_materials", SIDING_MATERIALS),
                ("roof_types", ROOF_TYPES),
            ):
                values = row.get(field)
                if values is not None and (
                    not isinstance(values, list)
                    or any(not isinstance(value, str) or value not in allowed for value in values)
                    or len(values) != len(set(values))
                ):
                    raise ValueError("Invalid color material/type availability.")
            if key.startswith("paint:") and row.get("roof_types"):
                raise ValueError("Paint colors cannot be assigned to a roof type.")
            if key.startswith("roof:") and row.get("siding_materials"):
                raise ValueError("Roof colors cannot be assigned to a siding material.")
            if any(
                allowed == "off" and uses[p] != "off"
                for p, allowed in definitions[key]["use"].items()
            ):
                raise ValueError(
                    "That color is not a choice for the selected Shed field."
                )
    with transaction.atomic():
        palette, created = (
            DesignerColorCatalog.objects.select_for_update().get_or_create(pk=1)
        )
        revision = None if created else palette.updated_at.isoformat()
        if not recovery and payload.get("revision") != revision:
            raise PaletteConflict(
                "Colors changed in another session. Reload before saving."
            )
        stored = palette.colors
        current = {c["id"]: c for c in resolve_catalog(stored, definitions)}
        explicitly_saved = {
            r["id"]
            for r in stored
            if isinstance(r, dict) and r.get("id") in definitions
        }
        order = list(current)
        if recovery:
            if not stored:
                recovered_order = list(
                    dict.fromkeys(
                        key for row in rows for key in _identities(row, definitions)
                    )
                )
                order = recovered_order + [
                    key for key in order if key not in recovered_order
                ]
            for row in rows:
                for key in _identities(row, definitions):
                    if current[key]["hex"] is None and row.get("hex"):
                        if key in explicitly_saved:
                            current[key] = {**current[key], "hex": row["hex"].lower()}
                        else:
                            current[key] = _settings(definitions[key], row)
            # Preserve the original list (including unrecognised names) for export/recovery.
            archive = list(stored)
            for row in rows:
                if row not in archive:
                    archive.append(row)
        else:
            order = [r["id"] for r in rows] + [key for key in order if key not in seen]
            for row in rows:
                key = row["id"]
                # Older clients omit material/type arrays; keep stored values.
                current[key] = _settings(
                    definitions[key], {**current[key], **row}
                )
            archive = stored
        # Never discard retired model IDs or the original legacy entries on a normal save.
        retained = [
            r for r in archive if isinstance(r, dict) and r.get("id") not in definitions
        ]
        next_colors = [
            {
                "id": key,
                "hex": current[key]["hex"],
                "use": current[key]["use"],
                "siding_materials": current[key]["siding_materials"],
                "roof_types": current[key]["roof_types"],
            }
            for key in order
        ] + retained
        if palette.colors != next_colors:
            palette.colors = next_colors
            palette.save(update_fields=["colors", "updated_at"])
        return palette_payload(palette, include_legacy=True)
