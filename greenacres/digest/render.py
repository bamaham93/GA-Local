"""Turn a built digest into an email: subject, HTML and a plain-text copy."""

from __future__ import annotations

from django.template.loader import render_to_string


def subject(digest) -> str:
    names = digest.store_names
    where = ", ".join(names) if names and len(names) <= 3 else ""
    prefix = f"Store digest: {where}" if where else "Store digest"
    return f"{prefix} ({digest.period_label})"


def html(digest) -> str:
    return render_to_string("digest/email.html", {"digest": digest})


def _shed_lines(rows, *, sold=False):
    lines = []
    for row in rows:
        parts = [row["serial"], row["size"], row["style"]]
        if sold:
            parts += [row["sale_type"], row["sold"]]
        else:
            parts.append(row["kind"])
        lines.append("  " + " | ".join(parts))
    return lines


def _load_lines(load):
    title = load["title"]
    if load["pickup"]:
        title += f", pickup {load['pickup']}"
    if load["late"]:
        title += " (PICKUP DATE PASSED, NOT RECEIVED)"
    lines = [title]
    lines += _shed_lines(load["sheds"])
    lines += [
        f"  Furniture PO {item['po']} | MFG {item['mfg'] or '-'}"
        for item in load["furniture"]
    ]
    return lines


def _store_section_lines(store, section, data):
    lines = [f"{store.name}: {section.label}".upper()]
    if section.key == "bottom_line":
        target = data["target"] or "not set"
        lines.append(
            f"Sheds in stock: {data['in_stock']} | Target: {target} | "
            f"Against target: {data['gap_text']}"
        )
        if data["target"]:
            lines.append(
                f"With {data['stock_coming']} stock sheds in the pipeline: "
                f"{data['after_pipeline_text']}."
            )
    elif section.key == "pipeline":
        lines.append(
            f"{data['stock_sheds']} stock sheds (GAGA), {data['customer_sheds']} "
            f"customer sheds, {data['total_sheds']} total sheds, "
            f"{data['furniture_pos']} furniture POs"
        )
        if data["scheduled"]:
            lines += ["", "Scheduled loads:"]
            for load in data["scheduled"]:
                lines += _load_lines(load)
        if data["planned"]:
            lines += ["", "Planned loads, not scheduled:"]
            for load in data["planned"]:
                lines += _load_lines(load)
        if data["unassigned"]:
            lines += ["", "Not on a load yet:"]
            lines += _shed_lines(data["unassigned"])
    elif section.key == "sheds_sold":
        summary = (
            f"{data['total']} sold: {data['stock']} stock sales, "
            f"{data['customer_orders']} customer orders"
        )
        if data["unknown"]:
            summary += f", {data['unknown']} not recorded"
        lines.append(summary + ".")
        lines += _shed_lines(data["rows"], sold=True)
        if data["more"]:
            lines.append(f"  And {data['more']} more.")
    return lines


def _global_section_lines(section, data):
    if section.key == "set_tags_sold":
        lines = [
            f"{section.label}, all stores".upper(),
            f"{data['pieces']} pieces across {data['items']} items.",
        ]
        lines += [
            f"  {row['item']} | sold {row['sold']} | left {row['left']}"
            for row in data["rows"]
        ]
        if data["more_items"]:
            lines.append(
                f"  And {data['more_items']} more items ({data['more_pieces']} pieces)."
            )
        return lines
    lines = [section.label.upper()]
    if section.key == "price_changes":
        lines += data["lines"]
    elif section.key == "website_mismatches":
        if data["fetched_at"]:
            lines.append(f"Website read {data['fetched_at']}")
        if data["not_listed"]:
            more = (
                f" and {data['not_listed_more']} more"
                if data["not_listed_more"]
                else ""
            )
            lines.append(
                f"In stock, not on the website: {', '.join(data['not_listed'])}{more}"
            )
        if data["listed_sold"]:
            more = (
                f" and {data['listed_sold_more']} more"
                if data["listed_sold_more"]
                else ""
            )
            lines.append(
                f"On the website, but sold: {', '.join(data['listed_sold'])}{more}"
            )
        if data["unmatched"]:
            lines.append(f"On the website, no matching shed: {data['unmatched']}")
    return lines


def text(digest) -> str:
    lines = ["Store digest", digest.period_label]
    for block in digest.store_blocks:
        lines += ["", "=" * 40, block.store.name.upper(), "=" * 40]
        for section, data in block.sections:
            lines += [""] + _store_section_lines(block.store, section, data)
    for section, data in digest.global_sections:
        lines += ["", "-" * 40] + _global_section_lines(section, data)
    return "\n".join(lines) + "\n"
