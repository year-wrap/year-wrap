"""The ``schema`` command: the structure of an export, without its data.

Printed: sheet names, header labels and the labels of label and value pairs
(digits masked), column types, row counts and the shapes of text cells. Never
printed: the value of a data cell.
"""

import re
import string
from collections import Counter
from datetime import date, time
from pathlib import Path

from year_wrap import __version__
from year_wrap.errors import InputError
from year_wrap.linkedin import aliases, reader, workbook
from year_wrap.linkedin.workbook import Row, Sheet
from year_wrap.values import NumericDate, parse_count, parse_date

LABEL_COLUMN_MAX_ROWS = 12
MAX_SHAPES = 5

_KEPT = frozenset(string.punctuation)


def shape(text: str) -> str:
    """Reduce ``text`` to its shape: letter runs to ``a``, digit runs to ``9``."""
    out: list[str] = []
    for character in text:
        if character.isdigit():
            mark = "9"
        elif character.isalpha():
            mark = "a"
        elif character.isspace():
            mark = " "
        elif character in _KEPT:
            mark = character
        else:
            mark = "?"
        if not (out and out[-1] == mark and mark in "9a "):
            out.append(mark)
    return "".join(out)


def mask_digits(text: str) -> str:
    """Replace every run of digits in a label with ``9``."""
    return re.sub(r"\d+", "9", " ".join(text.split()))


def cell_type(cell: object) -> str:
    """Name the type of a cell value."""
    if cell is None:
        return "empty"
    if isinstance(cell, bool):
        return "boolean"
    if isinstance(cell, int | float):
        return "number"
    if isinstance(cell, str):
        return "text"
    if isinstance(cell, date):
        return "date"
    if isinstance(cell, time):
        return "time"
    return "other"


def describe(path: Path) -> list[str]:
    """Return the lines of the structure report for the export at ``path``."""
    sheets = workbook.load(path)
    lines = [
        "schema report: structure only, no data cell values. Read it before sharing it.",
        f"tool version: {__version__}",
        f"supported schema versions: {', '.join(aliases.SUPPORTED_SCHEMA_VERSIONS)}",
        f"file name shape: {shape(path.name)}",
        "file name follows the pattern the name is read from: "
        + _yes(reader.name_from(path.name) is not None),
        f"sheets: {len(sheets)}",
    ]
    for number, sheet in enumerate(sheets, start=1):
        lines.append("")
        lines.extend(_describe_sheet(number, sheet))
    lines.append("")
    lines.extend(_describe_parse(sheets))
    return lines


def _header_row(sheet: Sheet) -> int | None:
    """Find the header: a row of known column names, else the first row of labels."""
    rows = sheet.rows[: reader.HEADER_SCAN_ROWS]
    for index, row in enumerate(rows):
        if sum(aliases.column_for(cell) is not None for cell in row) >= 2:
            return index
    for index, row in enumerate(rows):
        filled = [cell for cell in row if cell is not None]
        if len(filled) >= 2 and all(isinstance(cell, str) for cell in filled):
            return index
    return None


def _label_row(row: Row) -> str:
    cells = [f'"{mask_digits(cell)}"' if isinstance(cell, str) else cell_type(cell) for cell in row]
    return " | ".join(cells) if cells else "(blank)"


def _describe_sheet(number: int, sheet: Sheet) -> list[str]:
    width = max((len(row) for row in sheet.rows), default=0)
    lines = [
        f'sheet {number}: "{mask_digits(sheet.title)}"',
        f"  rows: {len(sheet.rows)}, columns: {width}",
    ]
    header = _header_row(sheet)
    if header is None:
        lines.append("  header row: none found")
        return lines

    for index in range(header + 1):
        kind = "header" if index == header else "above header"
        lines.append(f"  row {index + 1} ({kind}): {_label_row(sheet.rows[index])}")

    recognized = sorted(
        name for cell in sheet.rows[header] if (name := aliases.column_for(cell)) is not None
    )
    lines.append(f"  recognized columns: {', '.join(recognized) or 'none'}")

    body = sheet.rows[header + 1 :]
    # A small sheet without a known table is read as label and value pairs.
    pairs = not recognized and len(sheet.rows) <= LABEL_COLUMN_MAX_ROWS
    for index, row in enumerate(body, start=header + 2):
        filled = [cell for cell in row if cell is not None]
        first = filled[0] if filled else None
        name = aliases.label_for(first)
        if name is not None:
            lines.append(f"  row {index}: recognized label '{name}'")
        elif pairs and len(filled) == 2 and isinstance(first, str) and _is_value(filled[1]):
            lines.append(f'  row {index}: label "{mask_digits(first)}"')

    lines.append(f"  rows below header: {len(body)}")
    for column in range(width):
        cells = [row[column] if column < len(row) else None for row in body]
        lines.extend(_describe_column(column, cells))
    return lines


def _is_value(cell: object) -> bool:
    return (
        not isinstance(cell, str) or parse_date(cell) is not None or parse_count(cell) is not None
    )


def _describe_column(column: int, cells: list[object]) -> list[str]:
    types = Counter(cell_type(cell) for cell in cells)
    counts = ", ".join(f"{name} x{count}" for name, count in sorted(types.items()))
    lines = [f"  column {column + 1}: {counts or 'no cells'}"]

    texts = [cell for cell in cells if isinstance(cell, str)]
    if texts:
        shapes = Counter(shape(text) for text in texts)
        ranked = sorted(shapes.items(), key=lambda item: (-item[1], item[0]))[:MAX_SHAPES]
        listed = ", ".join(f'"{form}" x{count}' for form, count in ranked)
        more = len(shapes) - len(ranked)
        lines.append(f"    text shapes: {listed}" + (f" (+{more} more)" if more > 0 else ""))

    numeric = [raw for text in texts if isinstance(raw := parse_date(text), NumericDate)]
    if numeric:
        first = "yes" if any(raw.first > 12 for raw in numeric) else "no"
        second = "yes" if any(raw.second > 12 for raw in numeric) else "no"
        lines.append(
            f"    numeric text dates: {len(numeric)}; first field above 12: {first}; "
            f"second field above 12: {second}"
        )
    return lines


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _describe_parse(sheets: tuple[Sheet, ...]) -> list[str]:
    try:
        export = reader.parse(sheets)
    except InputError as error:
        return [f"parse: failed: {error}"]

    lines = [
        f"parse: ok, schema version {export.schema_version}",
        f"  daily: {len(export.daily)} consecutive days",
        "  text date order: " + (export.date_order.value if export.date_order else "not needed"),
    ]
    if export.impressions_total is None:
        lines.append("  overview impressions total: absent")
    else:
        same = export.impressions_total == sum(row.impressions for row in export.daily)
        lines.append(f"  overview impressions total equals the daily sum: {_yes(same)}")
    lines.append(
        f"  members reached: {'present' if export.members_reached is not None else 'absent'}"
    )

    if export.followers is None:
        lines.append("  followers: absent")
    else:
        days = {day for day, _ in export.followers}
        covered = all(row.day in days for row in export.daily)
        lines.append(
            f"  followers: {len(export.followers)} days; covers every daily day: {_yes(covered)}"
        )

    if export.posts is None:
        lines.append("  top posts: absent")
    else:
        posts = export.posts
        lines.append(
            f"  top posts: {len(posts)}; "
            f"without impressions: {sum(post.impressions is None for post in posts)}; "
            f"without engagements: {sum(post.engagements is None for post in posts)}; "
            f"without publish date: {sum(post.published is None for post in posts)}"
        )

    if export.demographics is None:
        lines.append("  demographics: absent")
    else:
        rows = export.demographics
        categories = ", ".join(sorted({row.category for row in rows}))
        bounds = sum(row.share.upper_bound for row in rows)
        lines.append(
            f"  demographics: read from the {export.demographics_kind or 'unnamed'} sheet; "
            f"{len(rows)} rows; categories: {categories}; "
            f"shares written as an upper bound: {bounds}"
        )
    return lines
