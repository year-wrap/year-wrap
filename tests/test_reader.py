"""Recognition of the export format."""

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import Build
from make_fixtures import Grid, Spec, grids

from year_wrap.errors import InputError
from year_wrap.linkedin import reader, workbook
from year_wrap.values import DateOrder

type Save = Callable[[dict[str, Grid]], Path]


def test_standard_fixture(standard: Path) -> None:
    export = reader.read(standard)
    assert export.window == (date(2026, 1, 1), date(2026, 12, 31))
    assert len(export.daily) == 365
    assert export.date_order is DateOrder.MONTH_FIRST
    assert export.followers is not None and len(export.followers) == 365
    assert export.posts is not None and len(export.posts) == 50
    assert all(post.impressions is not None for post in export.posts)
    assert sum(post.engagements is None for post in export.posts) == 16
    assert export.demographics is not None and len(export.demographics) == 18
    assert export.demographics_kind == "content"
    assert export.impressions_total == sum(row.impressions for row in export.daily)
    assert export.members_reached is not None


def test_text_numbers_and_dates_give_the_same_figures(build: Build) -> None:
    plain = reader.read(build("plain.xlsx"))
    as_text = reader.read(build("text.xlsx", date_style="mdy", number_style="grouped"))
    assert as_text.daily == plain.daily
    assert as_text.followers == plain.followers
    assert as_text.posts == plain.posts
    assert as_text.date_order is DateOrder.MONTH_FIRST


@pytest.mark.parametrize(
    ("style", "order"),
    [("dmy", DateOrder.DAY_FIRST), ("iso", None), ("mdy", DateOrder.MONTH_FIRST)],
)
def test_date_order_comes_from_the_daily_series(
    build: Build, style: str, order: DateOrder | None
) -> None:
    # Twelve days in which every date reads as valid in both orders.
    export = reader.read(build(date_style=style, days=12, start=date(2026, 1, 1)))
    assert export.date_order is order
    assert export.window == (date(2026, 1, 1), date(2026, 1, 12))


def test_ambiguous_dates_fail(save_grids: Save) -> None:
    path = save_grids({"ENGAGEMENT": [["Date", "Impressions", "Engagements"], ["1/2/2026", 5, 1]]})
    with pytest.raises(InputError, match="ambiguous"):
        reader.read(path)


def test_gap_in_daily_series_fails(save_grids: Save) -> None:
    rows: Grid = [[date(2026, 1, day), 5, 1] for day in (1, 2, 4)]
    path = save_grids({"ENGAGEMENT": [["Date", "Impressions", "Engagements"], *rows]})
    with pytest.raises(InputError, match="not consecutive"):
        reader.read(path)


def test_only_the_daily_series_is_required(build: Build) -> None:
    export = reader.read(build(sheets=frozenset({"ENGAGEMENT"})))
    assert export.demographics is None
    assert export.followers is None
    assert export.impressions_total is None
    assert export.members_reached is None
    assert export.posts is None


def test_demographics_in_two_sheets(build: Build) -> None:
    one = reader.read(build("one.xlsx", demographics_sheets=1))
    two = reader.read(build("two.xlsx", demographics_sheets=2))
    assert two.demographics == one.demographics
    assert one.demographics_kind is None


def test_sheets_are_found_by_header_not_by_name_or_position(save_grids: Save) -> None:
    source = grids(Spec(days=30, demographics_sheets=1))
    renamed = {f"Sheet {index}": grid for index, grid in enumerate(reversed(source.values()))}
    # Columns in another order, with an unknown column and blank rows around.
    daily = next(
        grid for grid in renamed.values() if grid[0] == ["Date", "Impressions", "Engagements"]
    )
    shuffled: Grid = [["A note"], [], ["Engagements", "Unknown", "Date", "Impressions"]]
    shuffled += [[row[2], "x", row[0], row[1]] for row in daily[1:]]
    shuffled += [[], [None, None, None, None]]
    daily[:] = shuffled
    renamed["Extra"] = [["Something", "else"], [1, 2]]

    export = reader.parse(workbook.load(save_grids(renamed)))
    expected = reader.parse(workbook.load(save_grids(source)))
    assert export == expected


def test_posts_in_only_one_table(save_grids: Save) -> None:
    source = grids(Spec(days=30))
    top = source["TOP POSTS"]
    top[3][0:3] = [None, None, None]
    top[4][4:7] = [None, None, None]
    export = reader.read(save_grids(source))
    assert export.posts is not None
    assert sum(post.engagements is None for post in export.posts) == 1
    assert sum(post.impressions is None for post in export.posts) == 1


def test_unrecognized_format_names_what_was_expected(save_grids: Save) -> None:
    path = save_grids({"Sheet": [["Day", "Views"], [date(2026, 1, 1), 5]]})
    with pytest.raises(InputError) as caught:
        reader.read(path)
    message = str(caught.value)
    for expected in ("'daily'", "'date'", "'impressions'", "'engagements'", "ENGAGEMENT", ": 1"):
        assert expected in message


def test_unreadable_cell_is_pointed_at_not_quoted(save_grids: Save) -> None:
    rows: Grid = [[date(2026, 1, 1) + timedelta(days=offset), 5, 1] for offset in range(5)]
    rows[3][1] = "SECRET"
    path = save_grids({"ENGAGEMENT": [["Date", "Impressions", "Engagements"], *rows]})
    with pytest.raises(InputError) as caught:
        reader.read(path)
    assert str(caught.value) == "daily.impressions: unreadable value at row 5"


def test_not_a_workbook(tmp_path: Path) -> None:
    path = tmp_path / "export.xlsx"
    path.write_text("SECRET, not a workbook")
    with pytest.raises(InputError, match="not a readable XLSX workbook"):
        reader.read(path)
    with pytest.raises(InputError, match="not found"):
        reader.read(tmp_path / "missing.xlsx")


def test_size_cap(tmp_path: Path) -> None:
    path = tmp_path / "export.xlsx"
    with open(path, "wb") as stream:
        stream.truncate(workbook.MAX_FILE_BYTES + 1)
    with pytest.raises(InputError, match="20 MB"):
        reader.read(path)


def test_export_is_not_modified(standard: Path) -> None:
    before = standard.read_bytes()
    reader.read(standard)
    assert standard.read_bytes() == before


@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        ("AggregateAnalytics_Jane Example_2026-01-01_2026-12-29.xlsx", "Jane Example"),
        ("AggregateAnalytics_Jane Example_2026-01-01_2026-12-29 (2).xlsx", "Jane Example"),
        ("AggregateAnalytics_Jane_2026-01-01_2026-12-29.xlsx", "Jane"),
        (
            "AggregateAnalytics_Anne-Marie O\u2019Neil Jr._2026-01-01_2026-12-29.xlsx",
            "Anne-Marie O\u2019Neil Jr.",
        ),
        ("AggregateAnalytics_Jane_Example_2026-01-01_2026-12-29.xlsx", "Jane Example"),
        ("AggregateAnalytics_Jane  Example_2026-01-01_2026-12-29.xlsx", "Jane Example"),
        (
            "AggregateAnalytics_\u041e\u043a\u0441\u0430\u043d\u0430 "
            "\u0428\u0435\u0432\u0447\u0435\u043d\u043a\u043e_2026-01-01_2026-12-29.xlsx",
            "\u041e\u043a\u0441\u0430\u043d\u0430 \u0428\u0435\u0432\u0447\u0435\u043d\u043a\u043e",
        ),
        ("aggregateanalytics_Jane Example_2026-01-01_2026-12-29.XLSX", "Jane Example"),
    ],
)
def test_name_from_file_name(file_name: str, expected: str) -> None:
    assert reader.name_from(file_name) == expected


@pytest.mark.parametrize(
    "file_name",
    [
        "AggregateAnalytics_2026-01-01_2026-12-29.xlsx",
        "AggregateAnalytics_Jane Example.xlsx",
        "AggregateAnalytics_Jane Example_2026-01-01.xlsx",
        "AggregateAnalytics_" + "A" * 81 + "_2026-01-01_2026-12-29.xlsx",
        "Jane Example_2026-01-01_2026-12-29.xlsx",
        "export.xlsx",
        "standard.xlsx",
    ],
)
def test_other_file_names_give_no_name(file_name: str) -> None:
    assert reader.name_from(file_name) is None


def test_read_takes_the_name_from_the_file_name(build: Build) -> None:
    named = build("AggregateAnalytics_Jane Example_2026-01-01_2026-12-31.xlsx")
    assert reader.read(named).name == "Jane Example"
    assert reader.read(build("export.xlsx")).name is None


def test_negative_engagements_are_read(build: Build) -> None:
    export = reader.read(build(date_style="mdy", negative_day=10, number_style="text"))
    assert export.daily[10].engagements == -3
    assert all(row.impressions >= 0 for row in export.daily)


def test_negative_impressions_are_refused(save_grids: Save) -> None:
    rows: Grid = [[date(2026, 1, 1), "-5", "1"], [date(2026, 1, 2), "5", "1"]]
    path = save_grids({"ENGAGEMENT": [["Date", "Impressions", "Engagements"], *rows]})
    with pytest.raises(InputError, match=r"daily\.impressions: unreadable value at row 2"):
        reader.read(path)


def test_sheet_of_recent_posts_is_not_the_top_posts(build: Build) -> None:
    with_recent = reader.read(build("with.xlsx"))
    without = reader.read(
        build(
            "without.xlsx",
            sheets=frozenset({"DEMOGRAPHICS", "DISCOVERY", "ENGAGEMENT", "FOLLOWERS", "TOP POSTS"}),
        )
    )
    assert with_recent.posts == without.posts
    assert with_recent.posts is not None and len(with_recent.posts) == 50
    # On its own, the sheet of recent posts gives no top posts.
    only_recent = reader.read(
        build("only.xlsx", sheets=frozenset({"ENGAGEMENT", "MOST RECENT POSTS"}))
    )
    assert only_recent.posts is None
    assert only_recent.impressions_total is None


def test_content_demographics_are_preferred_and_kept_apart(save_grids: Save) -> None:
    source = grids(Spec(days=30))
    content = reader.read(save_grids(source))
    assert content.demographics_kind == "content"
    assert content.demographics is not None and len(content.demographics) == 18

    audience_rows = source["AUDIENCE DEMOGRAPHICS"]
    assert audience_rows != source["CONTENT DEMOGRAPHICS"]
    del source["CONTENT DEMOGRAPHICS"]
    audience = reader.read(save_grids(source))
    assert audience.demographics_kind == "audience"
    assert audience.demographics != content.demographics


@pytest.mark.parametrize("label", ["Job title", "Job titles", "Location", "Company", "Industry"])
def test_category_names_in_either_number(save_grids: Save, label: str) -> None:
    daily: Grid = [["Date", "Impressions", "Engagements"], [date(2026, 1, 1), 5, 1]]
    demographics: Grid = [["Top Demographics", "Value", "Percentage"], [label, "Example", "12%"]]
    export = reader.read(save_grids({"DEMOGRAPHICS": demographics, "ENGAGEMENT": daily}))
    assert export.demographics is not None and len(export.demographics) == 1
