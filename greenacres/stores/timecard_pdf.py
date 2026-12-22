"""Locate Crystal Reports fields in PDF points and edit only mapped punches."""

import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LTTextLine
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .timecards import (
    CODE_FIRST_RE,
    CODE_LAST_RE,
    HOURS_RE,
    TIME_RE,
    ParsedTimeCardEntry,
    normalize_time,
    parse_time,
)

FIELDS = ("start_1", "end_1", "start_2", "end_2")


def _lines(container):
    for obj in container:
        if isinstance(obj, LTTextLine):
            yield obj
        elif hasattr(obj, "__iter__"):
            yield from _lines(obj)


def _rows(page):
    # Crystal prints usernames, dates and hours out of order, on slightly
    # different baselines. Keep column coordinates even for incomplete shifts.
    lines = sorted(_lines(page), key=lambda line: -line.y0)
    row = []
    for line in lines:
        if row and row[0].y0 - line.y0 > 4:
            yield sorted(row, key=lambda item: item.x0)
            row = []
        row.append(line)
    if row:
        yield sorted(row, key=lambda item: item.x0)


def _text(line):
    return line.get_text().strip()


def locate_report(data):
    entries = []
    layout = {"rows": [], "lines": []}
    name = code = ""
    for number, page in enumerate(extract_pages(BytesIO(data)), 1):
        columns = None
        previous = []
        # pdfminer 20250506 can return Crystal text relative to the top edge.
        rows = list(_rows(page))
        offset = (
            page.height
            if rows and max(line.y1 for row in rows for line in row) <= 0
            else 0
        )
        for row in rows:
            labels = [_text(line) for line in row]
            if labels[0] == "Date" and "Hours" in labels:
                columns = [
                    line.x0
                    for line in row
                    if _text(line) in ("Start Time", "Stop Time")
                ]
                if len(columns) != 4:
                    raise ValueError("Unrecognized time-card columns.")
                header = " ".join(map(_text, previous))
                if first := CODE_FIRST_RE.fullmatch(header):
                    code, name = first.groups()
                elif last := CODE_LAST_RE.fullmatch(header):
                    code, name = last[2], last[1].strip()
                else:
                    raise ValueError("Unrecognized employee header.")
                hours_x = row[-1].x0
            elif columns and re.match(r"^\d{1,2}/\d{1,2}/\d{4}", labels[0]):
                date = datetime.strptime(labels[0].split()[0], "%m/%d/%Y").date()
                times = [""] * 4
                hours = None
                for line in row:
                    value = _text(line)
                    if line.x0 >= hours_x - 8 and HOURS_RE.fullmatch(value):
                        hours = Decimal(value)
                    elif TIME_RE.fullmatch(value.replace(" ", "")):
                        index = min(range(4), key=lambda i: abs(line.x0 - columns[i]))
                        if abs(columns[index] - line.x0) > 12 or times[index]:
                            raise ValueError("Ambiguous punch column.")
                        times[index] = normalize_time(value)
                entries.append(
                    ParsedTimeCardEntry(
                        code, name, date, date.strftime("%A"), *times, hours
                    )
                )
                layout["rows"].append(
                    dict(
                        page=number,
                        x=columns,
                        y=row[0].y0 + offset + 2,
                        times=times,
                        name=name,
                        date=date.isoformat(),
                    )
                )
            for line in row:
                if "Manager Signature" in _text(line):
                    marks = [
                        char
                        for char in line
                        if isinstance(char, LTChar) and char.get_text() == "_"
                    ]
                    if marks:
                        layout["lines"].append(
                            dict(
                                page=number,
                                name=name,
                                x=marks[0].x0,
                                y=marks[0].y0 + offset + 1,
                                width=marks[-1].x1 - marks[0].x0,
                            )
                        )
            previous = row
    return entries, layout


def _corrections(report):
    entries = report.batch.entries.in_bulk()
    rows = report.layout["rows"]
    if set(entries) != {row["id"] for row in rows}:
        raise ValueError(
            "Rows were added or removed. Re-import the original to match the PDF."
        )
    changes = {}
    for row in rows:
        entry = entries[row["id"]]
        if entry.employee_name != row["name"] or str(entry.work_date) != row["date"]:
            raise ValueError(
                "Restore original employee names and dates before exporting."
            )
        for field, old, x in zip(FIELDS, row["times"], row["x"]):
            value = getattr(entry, field).strip()
            minutes = parse_time(value)
            if value and minutes is None:
                raise ValueError(
                    f"Invalid punch for {entry.employee_name} on {entry.work_date}."
                )
            if minutes == parse_time(old):
                continue
            label = ""
            if minutes is not None:
                hour, minute = divmod(minutes, 60)
                label = (
                    f"{hour % 12 or 12}:{minute:02}:00{'PM' if hour >= 12 else 'AM'}"
                )
            changes.setdefault(row["page"], []).append((x, row["y"], old, label))
    return changes


def _remove_times(page, changes):
    # Remove the original text operations too, so copying/searching the
    # corrected PDF doesn't reveal a second, contradictory punch.
    targets = [(x, y) for x, y, old, _ in changes if old]
    if not targets:
        return
    positions = []

    def visit(op, args, cm, tm):
        if op in (b"Tj", b"TJ"):
            positions.append(
                (
                    tm[4] * cm[0] + tm[5] * cm[2] + cm[4],
                    tm[4] * cm[1] + tm[5] * cm[3] + cm[5],
                )
            )

    page.extract_text(visitor_operand_before=visit)
    stream = page.get_contents()
    indices = [i for i, (_, op) in enumerate(stream.operations) if op in (b"Tj", b"TJ")]
    if len(indices) != len(positions):
        raise ValueError("Unsupported PDF text structure.")
    remove = set()
    for x, y in targets:
        matches = [
            i
            for i, (px, py) in zip(indices, positions)
            if abs(px - x) < 13 and abs(py - y) < 4
        ]
        if len(matches) != 1:
            raise ValueError("Cannot safely isolate the old punch in this PDF.")
        remove.update(matches)
    stream.operations = [
        item for i, item in enumerate(stream.operations) if i not in remove
    ]
    page.replace_contents(stream)


def export_report(report, placements, upload):
    changes = _corrections(report)
    lines = report.layout["lines"]
    signatures = {}
    if not isinstance(placements, list) or len(placements) > len(lines):
        raise ValueError("Invalid signature selection.")
    if placements:
        if not upload or upload.size > 1024 * 1024:
            raise ValueError("Choose a signature image under 1 MB.")
        image = Image.open(upload, formats=["PNG"])
        if image.width > 2000 or image.height > 1000:
            raise ValueError("Signature image is too large.")
        signature = ImageReader(image.convert("RGBA"))
        seen = set()
        for item in placements:
            if (
                not isinstance(item, list)
                or len(item) != 4
                or any(type(n) is not int for n in item)
            ):
                raise ValueError("Invalid signature position.")
            index, dx, dy, width = item
            if (
                index in seen
                or not 0 <= index < len(lines)
                or abs(dx) > 80
                or abs(dy) > 32
                or not 40 <= width <= 200
            ):
                raise ValueError("Signature outside the allowed area.")
            seen.add(index)
            line = lines[index]
            height = min(60, width * image.height / image.width)
            width = height * image.width / image.height
            signatures.setdefault(line["page"], []).append(
                (
                    line["x"] + (line["width"] - width) / 2 + dx,
                    line["y"] - height / 2 - dy,
                    width,
                    height,
                )
            )
    writer = PdfWriter()
    for number, source in enumerate(
        PdfReader(BytesIO(bytes(report.original))).pages, 1
    ):
        # Crystal shares indirect page boxes which pypdf 5 otherwise duplicates.
        source.mediabox = source.mediabox
        source.cropbox = source.cropbox
        page = writer.add_page(source)
        if number not in changes and number not in signatures:
            continue
        if page.rotation or page.mediabox.left or page.mediabox.bottom:
            raise ValueError("Unsupported page rotation or offset.")
        edits = changes.get(number, [])
        _remove_times(page, edits)
        layer = BytesIO()
        canvas = Canvas(
            layer, pagesize=(float(page.mediabox.width), float(page.mediabox.height))
        )
        canvas.setFont("Times-Roman", 9)
        canvas.setFillColorRGB(1, 0, 0)
        for x, y, _, label in edits:
            if label:
                canvas.drawString(x + 2, y, label)
        for box in signatures.get(number, []):
            canvas.drawImage(signature, *box, mask="auto")
        canvas.showPage()
        canvas.save()
        page.merge_page(PdfReader(layer).pages[0])
    result = BytesIO()
    writer.write(result)
    return result.getvalue()
