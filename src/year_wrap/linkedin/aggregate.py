"""Totals, chart buckets and the list of blocks for one period."""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from year_wrap.errors import UsageError
from year_wrap.linkedin.reader import Demographic, Export, Post
from year_wrap.periods import divide
from year_wrap.text import DEFAULT_LOCALE, LOCALES, Locale, format_date

BLOCKS = (
    "ad-value",
    "best-day",
    "daily-average",
    "demographics",
    "description",
    "engagement-rate",
    "engagements",
    "followers",
    "impressions",
    "monthly-engagements",
    "monthly-followers",
    "monthly-impressions",
    "name",
    "period",
    "photo",
    "reached",
    "top-posts",
    "topics",
    "weekday-impressions",
)
# The order in which demographic categories are offered to the card.
DEMOGRAPHIC_ORDER = (
    "job_titles",
    "industries",
    "company_size",
    "seniority",
    "companies",
    "locations",
)
MAX_DEMOGRAPHICS = 3
MAX_POSTS = 5

_NARROWER = "the period is narrower than the export"
_NOT_IN_EXPORT = "not in the export"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    cpm: Decimal | None = None
    currency: str = "USD"
    demographics: bool = False
    # A line about the member, typed by the user. The export holds none.
    description: str | None = None
    hidden: frozenset[str] = frozenset()
    # Code of the locale whose number format is used.
    locale: str = DEFAULT_LOCALE
    # A display name typed by the user. It replaces the one in the file name.
    name: str | None = None
    # Whether the user supplied a profile photo. The export holds none.
    photo: bool = False
    # "dark" or "light".
    theme: str = "dark"
    # Main topics, typed by the user. The export has no post text to take
    # them from.
    topics: tuple[str, ...] = ()
    period_from: date | None = None
    period_to: date | None = None
    year: int | None = None


@dataclass(frozen=True)
class AdValue:
    """What the impressions would have cost at the rate the user supplied."""

    amount: int
    currency: str
    rate: Decimal


@dataclass(frozen=True)
class Bucket:
    """One month or week of the breakdown. ``start`` and ``end`` are inclusive."""

    end: date
    engagements: int
    impressions: int
    label: str
    # None when the followers series does not cover the period.
    new_followers: int | None
    start: date


@dataclass(frozen=True)
class Report:
    """Everything the card, the animation and the summary are drawn from."""

    ad_value: AdValue | None
    # The day with the most impressions and its count; the earliest on a tie.
    best_day: tuple[date, int]
    blocks: tuple[str, ...]
    bucket_kind: str
    buckets: tuple[Bucket, ...]
    # Each day of the period: the day, its impressions, its engagements and
    # its new followers (None when the followers series does not cover it).
    daily: tuple[tuple[date, int, int, int | None], ...]
    # Impressions per day of the period, rounded half up.
    daily_average: int
    demographics: tuple[Demographic, ...]
    demographics_kind: str | None
    description: str | None
    # Engagements per 100 impressions, in tenths of a percent, rounded half
    # up. None when the period has no impressions.
    engagement_rate_tenths: int | None
    engagements: int
    impressions: int
    locale: Locale
    members_reached: int | None
    name: str | None
    new_followers: int | None
    period: tuple[date, date]
    period_label: str
    posts: tuple[Post, ...]
    skipped: tuple[tuple[str, str], ...]
    theme: str
    topics: tuple[str, ...]
    warnings: tuple[str, ...]
    # Impressions on each day of the week, from Monday.
    weekday_impressions: tuple[int, ...]


def build(export: Export, options: Options) -> Report:
    """Aggregate ``export`` over the period ``options`` selects."""
    locale = LOCALES[options.locale]
    start, end = _period(export.window, options)
    whole_window = (start, end) == export.window
    daily = [row for row in export.daily if start <= row.day <= end]
    impressions = sum(row.impressions for row in daily)
    engagements = sum(row.engagements for row in daily)

    blocks: set[str] = set()
    skipped: list[tuple[str, str]] = []

    def wanted(block: str) -> bool:
        return block not in options.hidden

    for block in (
        "best-day",
        "daily-average",
        "engagements",
        "impressions",
        "monthly-engagements",
        "monthly-impressions",
        "period",
        "weekday-impressions",
    ):
        if wanted(block):
            blocks.add(block)
    # The name the user typed, else the one LinkedIn put in the file name.
    name = options.name or export.name
    if wanted("name"):
        if name:
            blocks.add("name")
        else:
            skipped.append(("name", "not in the file name; pass --name to add one"))

    # Drawn only when the user supplies them.
    if options.description and wanted("description"):
        blocks.add("description")
    if options.photo and wanted("photo"):
        blocks.add("photo")
    if options.topics and wanted("topics"):
        blocks.add("topics")

    ad_value = None
    if options.cpm is not None and wanted("ad-value"):
        amount = (impressions * options.cpm / 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        ad_value = AdValue(amount=int(amount), currency=options.currency, rate=options.cpm)
        blocks.add("ad-value")

    engagement_rate_tenths = None
    if impressions:
        # A day can have negative engagements; a rate below zero is drawn as zero.
        engagement_rate_tenths = max(0, (engagements * 2000 + impressions) // (2 * impressions))
    if wanted("engagement-rate"):
        if engagement_rate_tenths is None:
            skipped.append(("engagement-rate", "no impressions in the period"))
        else:
            blocks.add("engagement-rate")

    members_reached = None
    if wanted("reached"):
        if export.members_reached is None:
            skipped.append(("reached", _NOT_IN_EXPORT))
        elif not whole_window:
            skipped.append(("reached", _NARROWER))
        else:
            members_reached = export.members_reached
            blocks.add("reached")

    # The series must cover every day of the period to be summed over it.
    by_day = dict(export.followers or ())
    covered = export.followers is not None and all(row.day in by_day for row in daily)
    new_followers = None
    for block in ("followers", "monthly-followers"):
        if not wanted(block):
            continue
        if export.followers is None:
            skipped.append((block, _NOT_IN_EXPORT))
        elif not covered:
            skipped.append((block, "the series does not cover the period"))
        else:
            blocks.add(block)
    if "followers" in blocks or "monthly-followers" in blocks:
        new_followers = sum(by_day[row.day] for row in daily)

    posts: tuple[Post, ...] = ()
    if wanted("top-posts"):
        if export.posts is None:
            skipped.append(("top-posts", _NOT_IN_EXPORT))
        else:
            posts = _top_posts(export.posts, start, end, whole_window)
            if posts:
                blocks.add("top-posts")
            else:
                skipped.append(("top-posts", "no posts with impressions in the period"))

    demographics: tuple[Demographic, ...] = ()
    if options.demographics and wanted("demographics"):
        if export.demographics is None:
            skipped.append(("demographics", _NOT_IN_EXPORT))
        elif not whole_window:
            skipped.append(("demographics", _NARROWER))
        else:
            demographics = _top_demographics(export.demographics)
            blocks.add("demographics")

    warnings = []
    if (
        whole_window
        and export.impressions_total is not None
        and export.impressions_total != impressions
    ):
        warnings.append(
            "the impressions total stated in the overview differs from the sum of the "
            "daily series; the card uses the daily sum"
        )

    series = tuple(
        (row.day, row.impressions, row.engagements, by_day[row.day] if covered else None)
        for row in daily
    )
    bucket_kind, buckets = _buckets(series)
    return Report(
        ad_value=ad_value,
        best_day=max(((row.day, row.impressions) for row in daily), key=lambda item: item[1]),
        blocks=tuple(sorted(blocks)),
        bucket_kind=bucket_kind,
        buckets=buckets,
        daily=series,
        daily_average=(2 * impressions + len(daily)) // (2 * len(daily)),
        demographics=demographics,
        demographics_kind=export.demographics_kind,
        description=options.description if "description" in blocks else None,
        engagement_rate_tenths=engagement_rate_tenths,
        engagements=engagements,
        impressions=impressions,
        locale=locale,
        members_reached=members_reached,
        name=name if "name" in blocks else None,
        new_followers=new_followers,
        period=(start, end),
        period_label=_period_label(start, end),
        posts=posts,
        skipped=tuple(sorted(skipped)),
        theme=options.theme,
        topics=options.topics if "topics" in blocks else (),
        warnings=tuple(warnings),
        weekday_impressions=tuple(
            sum(row.impressions for row in daily if row.day.weekday() == weekday)
            for weekday in range(7)
        ),
    )


def _period(window: tuple[date, date], options: Options) -> tuple[date, date]:
    first, last = window
    if options.year is not None:
        if options.period_from or options.period_to:
            raise UsageError("--year cannot be combined with --from or --to")
        start, end = date(options.year, 1, 1), date(options.year, 12, 31)
    else:
        start, end = options.period_from or first, options.period_to or last
    if start > end:
        raise UsageError("the period ends before it starts")
    if start > last or end < first:
        raise UsageError("the period does not overlap the dates the export covers")
    return max(start, first), min(end, last)


def _period_label(start: date, end: date) -> str:
    # A bare year is printed only when the whole calendar year is covered.
    if start == date(start.year, 1, 1) and end == date(start.year, 12, 31):
        return str(start.year)
    return f"{format_date(start)} \N{EN DASH} {format_date(end)}"


def _buckets(
    days: tuple[tuple[date, int, int, int | None], ...],
) -> tuple[str, tuple[Bucket, ...]]:
    """Sum the daily figures over the months or weeks of the period."""
    kind, parts = divide([day[0] for day in days])
    buckets = []
    for division, positions in parts:
        members = [days[position] for position in positions]
        followers = [count for _, _, _, count in members if count is not None]
        buckets.append(
            Bucket(
                end=division.end,
                engagements=sum(member[2] for member in members),
                impressions=sum(member[1] for member in members),
                label=division.label,
                new_followers=sum(followers) if len(followers) == len(members) else None,
                start=division.start,
            )
        )
    return kind, tuple(buckets)


def _top_posts(
    posts: tuple[Post, ...], start: date, end: date, whole_window: bool
) -> tuple[Post, ...]:
    ranked = [
        post
        for post in posts
        if post.impressions is not None
        and (whole_window or (post.published is not None and start <= post.published <= end))
    ]
    ranked.sort(
        key=lambda post: (
            -(post.impressions or 0),
            post.published or date.min,
            post.url,
        )
    )
    return tuple(ranked[:MAX_POSTS])


def _top_demographics(rows: tuple[Demographic, ...]) -> tuple[Demographic, ...]:
    # The largest value of each category. A share known only as an upper bound
    # ranks below every exact share.
    best: dict[str, Demographic] = {}
    for row in rows:
        current = best.get(row.category)
        if current is None or _rank(row) > _rank(current):
            best[row.category] = row
    ordered = [best[category] for category in DEMOGRAPHIC_ORDER if category in best]
    return tuple(ordered[:MAX_DEMOGRAPHICS])


def _rank(row: Demographic) -> tuple[bool, Decimal]:
    return (not row.share.upper_bound, row.share.percent)
