"""Turn the grids of a workbook into a typed export."""

import dataclasses
import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from year_wrap.errors import InputError
from year_wrap.linkedin import aliases, workbook
from year_wrap.linkedin.workbook import Row, Sheet
from year_wrap.values import DateOrder, NumericDate, Share, parse_count, parse_date, parse_share

HEADER_SCAN_ROWS = 30

MAX_NAME_LENGTH = 80

# AggregateAnalytics_<name>_<first day>_<last day>, with an optional " (1)" a
# browser adds to a second download.
_FILE_NAME = re.compile(
    r"AggregateAnalytics_(?P<name>.+)_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}(?:\s*\(\d+\))?\.xlsx",
    re.IGNORECASE,
)

type RawDate = date | NumericDate


@dataclass(frozen=True)
class DailyRow:
    """One day of the daily series."""

    day: date
    engagements: int
    impressions: int


@dataclass(frozen=True)
class Demographic:
    """One row of the demographics table."""

    category: str
    share: Share
    value: str


@dataclass(frozen=True)
class Post:
    """One post of the top posts tables, with its figures as exported."""

    engagements: int | None
    impressions: int | None
    published: date | None
    url: str


@dataclass
class _PostDraft:
    engagements: int | None = None
    impressions: int | None = None
    published: RawDate | None = None


@dataclass(frozen=True)
class Export:
    """Everything read from one export. Optional tables are None when absent."""

    daily: tuple[DailyRow, ...]
    date_order: DateOrder | None
    demographics: tuple[Demographic, ...] | None
    # What the demographics describe: "content" (the people who saw the
    # posts), "audience" (the followers), or None when the sheet does not say.
    demographics_kind: str | None
    followers: tuple[tuple[date, int], ...] | None
    impressions_total: int | None
    members_reached: int | None
    # The member's name, from the file name of the export. None when the file
    # name does not follow LinkedIn's pattern.
    name: str | None
    posts: tuple[Post, ...] | None
    schema_version: str

    @property
    def window(self) -> tuple[date, date]:
        """First and last day the export covers."""
        return self.daily[0].day, self.daily[-1].day


def read(path: Path) -> Export:
    """Read and validate the export at ``path``."""
    return dataclasses.replace(parse(workbook.load(path)), name=name_from(path.name))


def name_from(file_name: str) -> str | None:
    """Return the member's name as LinkedIn writes it into the file name.

    ``AggregateAnalytics_Jane Doe_2026-01-01_2026-12-29.xlsx`` gives
    ``Jane Doe``. Any other file name gives None: the tool does not guess.
    """
    match = _FILE_NAME.fullmatch(file_name)
    if not match:
        return None
    name = " ".join(match.group("name").replace("_", " ").split())
    if not name or len(name) > MAX_NAME_LENGTH or not name.isprintable():
        return None
    return name


def parse(sheets: Sequence[Sheet]) -> Export:
    """Parse loaded sheets. Raises InputError when the format is not recognized."""
    order = _Order()
    daily = _daily(sheets, order)
    followers = _followers(sheets, order)
    posts = _posts(sheets, order)
    demographics, demographics_kind = _demographics(sheets)
    return Export(
        daily=daily,
        date_order=order.value,
        demographics=demographics,
        demographics_kind=demographics_kind,
        followers=followers,
        impressions_total=_overview(sheets, "impressions_total"),
        members_reached=_overview(sheets, "members_reached"),
        name=None,
        posts=posts,
        schema_version=aliases.SCHEMA_VERSION,
    )


class _Order:
    """The field order of numeric text dates, once the file has settled it."""

    def __init__(self) -> None:
        self.value: DateOrder | None = None

    def settle(
        self,
        raws: Sequence[RawDate | None],
        table: str,
        *,
        consecutive: bool = False,
        tie_break: bool = False,
    ) -> list[date | None]:
        """Resolve ``raws`` to dates, fixing the order of the file if needed.

        With ``consecutive`` the dates must be consecutive days. With
        ``tie_break`` that property only decides between the two orders when
        both give valid dates.
        """
        if not any(isinstance(raw, NumericDate) for raw in raws):
            dates = [raw if isinstance(raw, date) else None for raw in raws]
            if consecutive and not _consecutive(dates):
                raise InputError(f"{table}.date: rows are not consecutive days")
            return dates

        candidates = [self.value] if self.value else list(DateOrder)
        resolved: dict[DateOrder, list[date | None]] = {}
        for candidate in candidates:
            attempt = _resolve_all(raws, candidate)
            if attempt is not None:
                resolved[candidate] = attempt
        if not resolved:
            raise InputError(f"{table}.date: text dates are not valid dates")
        if consecutive or (tie_break and len(resolved) > 1):
            resolved = {
                candidate: found for candidate, found in resolved.items() if _consecutive(found)
            }
            if not resolved and consecutive:
                raise InputError(f"{table}.date: rows are not consecutive days")
        if len(resolved) != 1:
            raise InputError(
                f"{table}.date: text dates are ambiguous between day-first and month-first"
            )
        self.value, settled = next(iter(resolved.items()))
        return settled


def _resolve_all(raws: Sequence[RawDate | None], order: DateOrder) -> list[date | None] | None:
    dates: list[date | None] = []
    for raw in raws:
        if isinstance(raw, NumericDate):
            resolved = raw.resolve(order)
            if resolved is None:
                return None
            dates.append(resolved)
        else:
            dates.append(raw)
    return dates


def _consecutive(dates: Sequence[date | None]) -> bool:
    days = [day for day in dates if day is not None]
    if len(days) != len(dates):
        return False
    steps = {later - earlier for earlier, later in itertools.pairwise(days)}
    return steps <= {timedelta(days=1)} or steps <= {timedelta(days=-1)}


def _cell(row: Row, column: int | None) -> object:
    return row[column] if column is not None and column < len(row) else None


def _find_header(sheet: Sheet, required: tuple[str, ...]) -> tuple[int, dict[str, int]] | None:
    for index, row in enumerate(sheet.rows[:HEADER_SCAN_ROWS]):
        columns: dict[str, int] = {}
        for position, cell in enumerate(row):
            name = aliases.column_for(cell)
            if name and name not in columns:
                columns[name] = position
        if all(name in columns for name in required):
            return index, columns
    return None


def _find_table(sheets: Sequence[Sheet], table: str) -> tuple[Sheet, int, dict[str, int]] | None:
    for sheet in sheets:
        found = _find_header(sheet, aliases.TABLES[table])
        if found:
            return sheet, *found
    return None


def _bad(table: str, column: str, row: int) -> InputError:
    return InputError(f"{table}.{column}: unreadable value at row {row}")


def _daily(sheets: Sequence[Sheet], order: _Order) -> tuple[DailyRow, ...]:
    found = _find_table(sheets, "daily")
    if not found:
        expected = ", ".join(f"'{name}'" for name in aliases.TABLES["daily"])
        versions = ", ".join(aliases.SUPPORTED_SCHEMA_VERSIONS)
        raise InputError(
            "unrecognized export format: expected the table 'daily' with the columns "
            f"{expected} (LinkedIn sheet '{aliases.EXPECTED_SHEETS['daily']}'); "
            f"supported schema versions: {versions}"
        )
    sheet, header, columns = found

    raws: list[RawDate | None] = []
    figures: list[tuple[int, int]] = []
    for index in range(header + 1, len(sheet.rows)):
        row = sheet.rows[index]
        cells = [_cell(row, columns[name]) for name in ("date", "impressions", "engagements")]
        if all(cell is None for cell in cells):
            continue
        raw = parse_date(cells[0])
        impressions = parse_count(cells[1])
        engagements = parse_count(cells[2], signed=True)
        if raw is None:
            raise _bad("daily", "date", index + 1)
        if impressions is None:
            raise _bad("daily", "impressions", index + 1)
        if engagements is None:
            raise _bad("daily", "engagements", index + 1)
        raws.append(raw)
        figures.append((impressions, engagements))
    if not raws:
        raise InputError("daily: the table has no rows")

    days = order.settle(raws, "daily", consecutive=True)
    rows = [
        DailyRow(day=day, engagements=engagements, impressions=impressions)
        for day, (impressions, engagements) in zip(days, figures, strict=True)
        if day is not None
    ]
    return tuple(sorted(rows, key=lambda row: row.day))


def _followers(sheets: Sequence[Sheet], order: _Order) -> tuple[tuple[date, int], ...] | None:
    found = _find_table(sheets, "followers")
    if not found:
        return None
    sheet, header, columns = found

    raws: list[RawDate | None] = []
    counts: list[int] = []
    for index in range(header + 1, len(sheet.rows)):
        row = sheet.rows[index]
        cells = [_cell(row, columns[name]) for name in ("date", "new_followers")]
        if all(cell is None for cell in cells):
            continue
        raw = parse_date(cells[0])
        count = parse_count(cells[1], signed=True)
        if raw is None:
            raise _bad("followers", "date", index + 1)
        if count is None:
            raise _bad("followers", "new_followers", index + 1)
        raws.append(raw)
        counts.append(count)
    if not raws:
        return None

    days = order.settle(raws, "followers", tie_break=True)
    by_day: dict[date, int] = {}
    for day, count in zip(days, counts, strict=True):
        if day is None or day in by_day:
            raise InputError("followers.date: a day appears more than once")
        by_day[day] = count
    return tuple(sorted(by_day.items()))


def _find_post_tables(sheet: Sheet) -> tuple[int, list[dict[str, int]]] | None:
    for index, row in enumerate(sheet.rows[:HEADER_SCAN_ROWS]):
        names = [aliases.column_for(cell) for cell in row]
        starts = [position for position, name in enumerate(names) if name == "post_url"]
        if not starts:
            continue
        if "post_type" in names:
            # The sheet of most recent posts: a different table, not read.
            return None
        tables = []
        for start, end in zip(starts, [*starts[1:], len(row)], strict=True):
            columns: dict[str, int] = {}
            for position in range(start, end):
                name = aliases.column_for(row[position])
                if name and name not in columns:
                    columns[name] = position
            if "impressions" in columns or "engagements" in columns:
                tables.append(columns)
        if tables:
            return index, tables
    return None


def _posts(sheets: Sequence[Sheet], order: _Order) -> tuple[Post, ...] | None:
    for sheet in sheets:
        found = _find_post_tables(sheet)
        if found:
            break
    else:
        return None
    header, tables = found

    merged: dict[str, _PostDraft] = {}
    for index in range(header + 1, len(sheet.rows)):
        row = sheet.rows[index]
        for columns in tables:
            cells = {name: _cell(row, position) for name, position in columns.items()}
            if all(cell is None for cell in cells.values()):
                continue
            url = cells["post_url"]
            if not isinstance(url, str):
                raise _bad("top_posts", "post_url", index + 1)
            draft = merged.setdefault(url.strip(), _PostDraft())
            # Every cell is checked. When a post is in both tables, the first
            # value read is kept.
            if cells.get("publish_date") is not None:
                raw = parse_date(cells["publish_date"])
                if raw is None:
                    raise _bad("top_posts", "publish_date", index + 1)
                if draft.published is None:
                    draft.published = raw
            for name in ("impressions", "engagements"):
                if cells.get(name) is None:
                    continue
                count = parse_count(cells[name], signed=name == "engagements")
                if count is None:
                    raise _bad("top_posts", name, index + 1)
                if getattr(draft, name) is None:
                    setattr(draft, name, count)
    if not merged:
        return None

    dated = [draft for draft in merged.values() if draft.published is not None]
    days = order.settle([draft.published for draft in dated], "top_posts")
    published = {id(draft): day for draft, day in zip(dated, days, strict=True)}
    return tuple(
        Post(
            engagements=draft.engagements,
            impressions=draft.impressions,
            published=published.get(id(draft)),
            url=url,
        )
        for url, draft in merged.items()
    )


def _demographics(sheets: Sequence[Sheet]) -> tuple[tuple[Demographic, ...] | None, str | None]:
    """Read the demographics, and say what they describe.

    The export has one sheet for the people who saw the content and one for
    the followers. The content sheet is preferred, because it belongs to the
    period. Sheets whose name says neither are read as one table.
    """
    found: dict[str | None, list[Demographic]] = {}
    for sheet in sheets:
        header = _find_header(sheet, aliases.TABLES["demographics"])
        if not header:
            continue
        title = aliases.normalize(sheet.title)
        kind = next(
            (name for name, word in aliases.DEMOGRAPHIC_SHEETS.items() if word in title), None
        )
        found.setdefault(kind, []).extend(_demographic_rows(sheet, *header))
    for kind in ("content", "audience", None):
        if found.get(kind):
            return tuple(found[kind]), kind
    return None, None


def _demographic_rows(sheet: Sheet, header: int, columns: dict[str, int]) -> list[Demographic]:
    rows = []
    for index in range(header + 1, len(sheet.rows)):
        row = sheet.rows[index]
        cells = [_cell(row, columns[name]) for name in ("category", "value", "share")]
        if all(cell is None for cell in cells):
            continue
        category = aliases.category_for(cells[0])
        if category is None:
            # A category this version does not know is left out.
            continue
        share = parse_share(cells[2])
        if not isinstance(cells[1], str):
            raise _bad("demographics", "value", index + 1)
        if share is None:
            raise _bad("demographics", "share", index + 1)
        rows.append(Demographic(category=category, share=share, value=cells[1].strip()))
    return rows


def _overview(sheets: Sequence[Sheet], label: str) -> int | None:
    for sheet in sheets:
        for row in sheet.rows[:HEADER_SCAN_ROWS]:
            filled = [cell for cell in row if cell is not None]
            if len(filled) == 2 and aliases.label_for(filled[0]) == label:
                count = parse_count(filled[1])
                if count is not None:
                    return count
    return None
