"""Periods, totals and buckets."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import Build
from make_fixtures import Grid

from year_wrap.errors import UsageError
from year_wrap.linkedin import aggregate, reader
from year_wrap.linkedin.aggregate import Options

type Save = Callable[[dict[str, Grid]], Path]


def test_whole_window(standard: Path) -> None:
    export = reader.read(standard)
    report = aggregate.build(export, Options())
    assert report.period == export.window
    assert report.period_label == "2026"
    assert report.impressions == sum(row.impressions for row in export.daily)
    assert report.engagements == sum(row.engagements for row in export.daily)
    assert report.new_followers == sum(count for _, count in export.followers or ())
    assert report.members_reached == export.members_reached
    assert report.bucket_kind == "month"
    assert len(report.buckets) == 12
    assert sum(bucket.impressions for bucket in report.buckets) == report.impressions
    assert len(report.posts) == 5
    assert report.posts[0].impressions == max(post.impressions or 0 for post in export.posts or ())
    assert report.blocks == (
        "best-day",
        "daily-average",
        "engagement-rate",
        "engagements",
        "followers",
        "impressions",
        "monthly-engagements",
        "monthly-followers",
        "monthly-impressions",
        "period",
        "reached",
        "top-posts",
        "weekday-impressions",
    )
    # The fixture's file name is not one LinkedIn would give, so it has no name.
    assert report.skipped == (("name", "not in the file name; pass --name to add one"),)
    assert report.warnings == ()


def test_window_short_of_a_calendar_year_prints_its_dates(worst_case: Path) -> None:
    report = aggregate.build(reader.read(worst_case), Options())
    assert report.period_label == "Dec 30, 2025 \N{EN DASH} Dec 29, 2026"
    # Partial months at both ends are drawn, so the buckets still add up.
    assert len(report.buckets) == 13
    assert sum(bucket.impressions for bucket in report.buckets) == report.impressions


def test_year_is_clipped_to_the_window(worst_case: Path) -> None:
    report = aggregate.build(reader.read(worst_case), Options(year=2026))
    assert report.period == (date(2026, 1, 1), date(2026, 12, 29))
    assert report.period_label == "Jan 1, 2026 \N{EN DASH} Dec 29, 2026"


def test_narrower_period(standard: Path) -> None:
    export = reader.read(standard)
    options = Options(demographics=True, period_from=date(2026, 3, 1), period_to=date(2026, 5, 20))
    report = aggregate.build(export, options)
    inside = [row for row in export.daily if date(2026, 3, 1) <= row.day <= date(2026, 5, 20)]
    assert report.impressions == sum(row.impressions for row in inside)
    assert report.bucket_kind == "week"
    assert sum(bucket.impressions for bucket in report.buckets) == report.impressions
    # Figures that exist only for the whole window are left off.
    assert report.members_reached is None
    assert report.demographics == ()
    assert ("demographics", "the period is narrower than the export") in report.skipped
    assert ("reached", "the period is narrower than the export") in report.skipped
    assert report.posts
    assert all(
        post.published and date(2026, 3, 1) <= post.published <= date(2026, 5, 20)
        for post in report.posts
    )


def test_period_boundary_between_weeks_and_months(build: Build) -> None:
    export = reader.read(build(days=93))
    assert aggregate.build(export, Options()).bucket_kind == "month"
    shorter = Options(period_to=export.daily[91].day)
    assert aggregate.build(export, shorter).bucket_kind == "week"


@pytest.mark.parametrize(
    "options",
    [
        Options(period_from=date(2027, 1, 1)),
        Options(period_from=date(2026, 5, 1), period_to=date(2026, 4, 1)),
        Options(period_to=date(2025, 1, 1)),
        Options(year=2024),
        Options(year=2026, period_from=date(2026, 2, 1)),
    ],
)
def test_unusable_periods(standard: Path, options: Options) -> None:
    with pytest.raises(UsageError):
        aggregate.build(reader.read(standard), options)


def test_missing_sheets_are_skipped_and_reported(build: Build) -> None:
    export = reader.read(build(sheets=frozenset({"ENGAGEMENT"})))
    report = aggregate.build(export, Options(demographics=True))
    assert report.blocks == (
        "best-day",
        "daily-average",
        "engagement-rate",
        "engagements",
        "impressions",
        "monthly-engagements",
        "monthly-impressions",
        "period",
        "weekday-impressions",
    )
    assert report.skipped == (
        ("demographics", "not in the export"),
        ("followers", "not in the export"),
        ("monthly-followers", "not in the export"),
        ("name", "not in the file name; pass --name to add one"),
        ("reached", "not in the export"),
        ("top-posts", "not in the export"),
    )


def test_hidden_blocks_are_neither_drawn_nor_reported(standard: Path) -> None:
    hidden = frozenset(
        {
            "best-day",
            "daily-average",
            "engagement-rate",
            "followers",
            "monthly-engagements",
            "monthly-followers",
            "monthly-impressions",
            "name",
            "reached",
            "top-posts",
            "weekday-impressions",
        }
    )
    report = aggregate.build(reader.read(standard), Options(hidden=hidden))
    assert report.blocks == ("engagements", "impressions", "period")
    assert report.skipped == ()
    assert report.new_followers is None


def test_total_mismatch_warns_without_numbers(build: Build) -> None:
    export = reader.read(build(total_offset=17))
    report = aggregate.build(export, Options())
    assert len(report.warnings) == 1
    assert not any(character.isdigit() for character in report.warnings[0])
    assert report.impressions == sum(row.impressions for row in export.daily)


def test_ad_value_needs_a_rate(standard: Path) -> None:
    export = reader.read(standard)
    assert aggregate.build(export, Options()).ad_value is None
    report = aggregate.build(export, Options(cpm=Decimal("12.5"), currency="EUR"))
    assert report.ad_value is not None
    assert report.ad_value.amount == round(Decimal(report.impressions) * Decimal("12.5") / 1000)
    assert report.ad_value.currency == "EUR"
    assert "ad-value" in report.blocks


def test_demographics_take_the_largest_share_per_category(standard: Path) -> None:
    export = reader.read(standard)
    report = aggregate.build(export, Options(demographics=True))
    assert [row.category for row in report.demographics] == [
        "job_titles",
        "industries",
        "company_size",
    ]
    for row in report.demographics:
        same = [other for other in export.demographics or () if other.category == row.category]
        exact = [other.share.percent for other in same if not other.share.upper_bound]
        assert row.share.percent == max(exact)


def test_followers_per_bucket_add_up(standard: Path) -> None:
    export = reader.read(standard)
    report = aggregate.build(export, Options())
    per_month = [bucket.new_followers for bucket in report.buckets]
    assert None not in per_month
    assert sum(count or 0 for count in per_month) == report.new_followers
    january = sum(count for day, count in export.followers or () if day.month == 1)
    assert per_month[0] == january

    weekly = aggregate.build(
        export, Options(period_from=date(2026, 3, 1), period_to=date(2026, 5, 20))
    )
    assert sum(bucket.new_followers or 0 for bucket in weekly.buckets) == weekly.new_followers


def test_followers_chart_needs_a_series_that_covers_the_period(save_grids: Save) -> None:
    header: list[object] = ["Date", "Impressions", "Engagements"]
    daily: Grid = [[date(2026, 1, day), 100, 5] for day in range(1, 11)]
    followers: Grid = [[date(2026, 1, day), 2] for day in range(1, 6)]
    export = reader.read(
        save_grids(
            {
                "ENGAGEMENT": [header, *daily],
                "FOLLOWERS": [["Date", "New followers"], *followers],
            }
        )
    )
    report = aggregate.build(export, Options())
    assert "monthly-followers" not in report.blocks
    assert ("monthly-followers", "the series does not cover the period") in report.skipped
    assert all(bucket.new_followers is None for bucket in report.buckets)

    covered = aggregate.build(export, Options(period_to=date(2026, 1, 5)))
    assert "monthly-followers" in covered.blocks
    assert covered.new_followers == 10


def test_followers_chart_without_the_tile(standard: Path) -> None:
    report = aggregate.build(reader.read(standard), Options(hidden=frozenset({"followers"})))
    assert "followers" not in report.blocks
    assert "monthly-followers" in report.blocks
    assert all(bucket.new_followers is not None for bucket in report.buckets)


def test_derived_figures(save_grids: Save) -> None:
    header: list[object] = ["Date", "Impressions", "Engagements"]
    rows: Grid = [
        [date(2026, 1, 1), 100, 3],
        [date(2026, 1, 2), 250, 4],
        [date(2026, 1, 3), 250, 2],
        [date(2026, 1, 4), 5, 0],
    ]
    report = aggregate.build(reader.read(save_grids({"ENGAGEMENT": [header, *rows]})), Options())
    # 605 impressions over 4 days is 151.25 a day.
    assert report.daily_average == 151
    # The earliest day wins a tie.
    assert report.best_day == (date(2026, 1, 2), 250)
    # 9 engagements per 605 impressions is 1.4876 percent.
    assert report.engagement_rate_tenths == 15


def test_engagement_rate_needs_impressions(save_grids: Save) -> None:
    header: list[object] = ["Date", "Impressions", "Engagements"]
    rows: Grid = [[date(2026, 1, day), 0, 0] for day in range(1, 4)]
    report = aggregate.build(reader.read(save_grids({"ENGAGEMENT": [header, *rows]})), Options())
    assert report.engagement_rate_tenths is None
    assert "engagement-rate" not in report.blocks
    assert ("engagement-rate", "no impressions in the period") in report.skipped
    assert report.daily_average == 0


def test_typed_name_replaces_the_one_in_the_file_name(build: Build) -> None:
    export = reader.read(build("AggregateAnalytics_Jane Example_2026-01-01_2026-12-31.xlsx"))
    assert aggregate.build(export, Options()).name == "Jane Example"
    assert aggregate.build(export, Options(name="J. Example")).name == "J. Example"
    hidden = aggregate.build(export, Options(hidden=frozenset({"name"})))
    assert hidden.name is None
    assert "name" not in hidden.blocks
    assert hidden.skipped == ()


def test_labels_do_not_depend_on_the_locale(worst_case: Path) -> None:
    export = reader.read(worst_case)
    for end in (None, date(2026, 2, 1)):
        english = aggregate.build(export, Options(period_to=end))
        ukrainian = aggregate.build(export, Options(locale="uk", period_to=end))
        assert ukrainian.period_label == english.period_label
        assert ukrainian.buckets == english.buckets
    assert english.bucket_kind == "week"
    assert english.buckets[0].label == "Dec 30"


def test_daily_series_and_monthly_engagements(standard: Path) -> None:
    export = reader.read(standard)
    report = aggregate.build(export, Options())
    assert len(report.daily) == 365
    assert [day[0] for day in report.daily] == [row.day for row in export.daily]
    assert sum(day[1] for day in report.daily) == report.impressions
    assert sum(day[2] for day in report.daily) == report.engagements
    assert sum(day[3] or 0 for day in report.daily) == report.new_followers
    assert sum(bucket.engagements for bucket in report.buckets) == report.engagements

    narrow = aggregate.build(
        export, Options(period_from=date(2026, 3, 1), period_to=date(2026, 3, 9))
    )
    assert [day[0] for day in narrow.daily] == [date(2026, 3, day) for day in range(1, 10)]


def test_negative_day_counts_in_the_totals(build: Build) -> None:
    export = reader.read(build(negative_day=10))
    report = aggregate.build(export, Options())
    assert report.engagements == sum(row.engagements for row in export.daily)
    assert report.daily[10][2] == -3
    assert report.engagement_rate_tenths is not None and report.engagement_rate_tenths >= 0


def test_engagement_rate_is_never_below_zero(save_grids: Save) -> None:
    header: list[object] = ["Date", "Impressions", "Engagements"]
    rows: Grid = [[date(2026, 1, 1), 100, -4], [date(2026, 1, 2), 100, 1]]
    report = aggregate.build(reader.read(save_grids({"ENGAGEMENT": [header, *rows]})), Options())
    assert report.engagements == -3
    assert report.engagement_rate_tenths == 0
