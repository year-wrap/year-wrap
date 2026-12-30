"""Read the content export of a LinkedIn page into typed figures.

The export has a sheet of figures per day and a sheet of posts. The title, the
link and the author of a post are never read.
"""

import itertools
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from year_wrap.errors import InputError
from year_wrap.linkedin import workbook
from year_wrap.linkedin.workbook import Row, Sheet
from year_wrap.values import parse_count

# How far down a sheet the row of column labels is looked for.
HEADER_ROWS = 5
METRICS = "metrics"
POSTS = "all posts"

_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
# The first bytes of a workbook in the old binary format.
_OLD_FORMAT = bytes.fromhex("d0cf11e0a1b11ae1")
_EXPECTED = (
    "unrecognized page export: expected a 'Metrics' sheet with the columns 'Date' and "
    "'Impressions (total)', as in the content export of a LinkedIn page"
)


@dataclass(frozen=True)
class Day:
    """The figures of one day, organic and sponsored together."""

    clicks: int
    comments: int
    day: date
    impressions: int
    reactions: int
    reposts: int
    # Impressions that were paid for, when the export says.
    sponsored: int

    @property
    def engagements(self) -> int:
        """Everything members did with the posts, as LinkedIn counts it for a page."""
        return self.clicks + self.comments + self.reactions + self.reposts


@dataclass(frozen=True)
class Post:
    """One post, known by its day and its figures only."""

    created: date | None
    engagements: int
    impressions: int


@dataclass(frozen=True)
class Content:
    """Everything read from one content export."""

    # Every day of the export, in order.
    days: tuple[Day, ...]
    # None when the export has no sheet of posts.
    posts: tuple[Post, ...] | None


def read(path: Path) -> Content:
    """Read and validate the content export at ``path``."""
    try:
        with open(path, "rb") as stream:
            old = stream.read(len(_OLD_FORMAT)) == _OLD_FORMAT
    except OSError:
        raise InputError("export file not found or not readable") from None
    if old:
        raise InputError(
            "the page export is in the old .xls format; open it in a spreadsheet "
            "program, save it as .xlsx and pass that file"
        )
    return parse(workbook.load(path))


def parse(sheets: tuple[Sheet, ...]) -> Content:
    """Parse the sheets of a content export."""
    by_title = {sheet.title.strip().lower(): sheet for sheet in sheets}
    metrics = by_title.get(METRICS)
    if metrics is None:
        raise InputError(_EXPECTED)
    posts = by_title.get(POSTS)
    return Content(days=_days(metrics), posts=_posts(posts) if posts is not None else None)


def _columns(sheet: Sheet, first: str) -> tuple[int, dict[str, int]]:
    """Find the row of labels that starts with ``first``, and where each label is."""
    for index, row in enumerate(sheet.rows[:HEADER_ROWS]):
        labels = [" ".join(cell.lower().split()) if isinstance(cell, str) else "" for cell in row]
        if labels and labels[0] == first:
            return index, {label: column for column, label in enumerate(labels) if label}
    raise InputError(_EXPECTED)


def _cell(row: Row, column: int | None) -> object:
    return row[column] if column is not None and column < len(row) else None


def _days(sheet: Sheet) -> tuple[Day, ...]:
    header, columns = _columns(sheet, "date")
    if "impressions (total)" not in columns:
        raise InputError(_EXPECTED)

    def count(row: Row, label: str, number: int, *, needed: bool = False) -> int:
        column = columns.get(label)
        if column is None and not needed:
            return 0
        # A day can be negative: more comments or reposts withdrawn than made.
        value = parse_count(_cell(row, column), signed=not needed)
        if value is None:
            raise InputError(f"metrics.{label}: unreadable value at row {number}")
        return value

    days = []
    for offset, row in enumerate(sheet.rows[header + 1 :]):
        if not row:
            continue
        number = header + offset + 2
        day = _date(_cell(row, columns["date"]))
        if day is None:
            raise InputError(f"metrics.date: unreadable value at row {number}")
        days.append(
            Day(
                clicks=count(row, "clicks (total)", number),
                comments=count(row, "comments (total)", number),
                day=day,
                impressions=count(row, "impressions (total)", number, needed=True),
                reactions=count(row, "reactions (total)", number),
                reposts=count(row, "reposts (total)", number),
                sponsored=count(row, "impressions (sponsored)", number),
            )
        )
    if not days:
        raise InputError("metrics: the export has no days")
    for earlier, later in itertools.pairwise(days):
        if later.day - earlier.day != timedelta(days=1):
            raise InputError("metrics.date: the days are not consecutive")
    return tuple(days)


def _posts(sheet: Sheet) -> tuple[Post, ...]:
    try:
        header, columns = _columns(sheet, "post title")
    except InputError:
        return ()
    if "impressions" not in columns:
        return ()
    posts = []
    for offset, row in enumerate(sheet.rows[header + 1 :]):
        if not row:
            continue
        number = header + offset + 2
        impressions = parse_count(_cell(row, columns["impressions"]))
        if impressions is None:
            raise InputError(f"all_posts.impressions: unreadable value at row {number}")
        engagements = 0
        for label in ("clicks", "comments", "likes", "reposts"):
            # A figure LinkedIn left empty counts as none.
            engagements += parse_count(_cell(row, columns.get(label))) or 0
        posts.append(
            Post(
                created=_date(_cell(row, columns.get("created date"))),
                engagements=engagements,
                impressions=impressions,
            )
        )
    return tuple(posts)


def _date(cell: object) -> date | None:
    """A date cell, or text as LinkedIn writes it for a page: month/day/year."""
    if isinstance(cell, datetime):
        return cell.date()
    if isinstance(cell, date):
        return cell
    if isinstance(cell, str):
        match = _DATE.fullmatch(cell.strip())
        if match:
            month, day, year = (int(part) for part in match.groups())
            try:
                return date(year, month, day)
            except ValueError:
                return None
    return None
