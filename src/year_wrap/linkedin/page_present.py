"""Turn the content export of a LinkedIn page into the review the renderer draws."""

import itertools
from dataclasses import dataclass

from year_wrap import __version__
from year_wrap.linkedin.page_reader import Content
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Tile
from year_wrap.text import DEFAULT_LOCALE, LOCALES, WEEKDAYS, format_date, format_day_month

BLOCKS = (
    "best-day",
    "clicks",
    "comments",
    "daily-average",
    "description",
    "engagement-rate",
    "impressions",
    "monthly-engagements",
    "monthly-impressions",
    "name",
    "period",
    "photo",
    "posts",
    "reactions",
    "reposts",
    "top-posts",
    "weekday-impressions",
)
BRAND = "LinkedIn"
MAX_POSTS = 5
SUMMARY_SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    description: str | None = None
    hidden: frozenset[str] = frozenset()
    locale: str = DEFAULT_LOCALE
    # The export does not hold the name of the page.
    name: str | None = None
    # Whether the user supplied a picture.
    photo: bool = False
    theme: str = "dark"


def build(content: Content, options: Options) -> Review:
    """Lay the figures of ``content`` out over the three screens."""
    locale = LOCALES[options.locale]
    days = content.days
    dates = tuple(day.day for day in days)
    impressions = [day.impressions for day in days]
    engagements = [day.engagements for day in days]
    total = sum(impressions)
    kind, parts = divide(dates)

    blocks: set[str] = set()
    skipped: list[tuple[str, str]] = []

    def wanted(block: str) -> bool:
        return block not in options.hidden

    def shown(block: str) -> bool:
        if wanted(block):
            blocks.add(block)
        return wanted(block)

    if options.name:
        shown("name")
    if options.description:
        shown("description")
    if options.photo:
        shown("photo")

    totals = []
    for block, icon, label, value in (
        ("reactions", "heart", "reactions", sum(day.reactions for day in days)),
        ("comments", "message-circle", "comments", sum(day.comments for day in days)),
        ("reposts", "repeat-2", "reposts", sum(day.reposts for day in days)),
        ("clicks", "mouse-pointer-click", "clicks", sum(day.clicks for day in days)),
    ):
        if shown(block):
            totals.append(Tile(icon, label, value))

    per_engagement = tuple(sum(engagements[index] for index in positions) for _, positions in parts)
    overview = []
    if shown("monthly-engagements"):
        overview.append(Chart("heart", f"ENGAGEMENTS PER {kind.upper()}", per_engagement))

    # Engagements per 100 impressions, in tenths of a percent, rounded half up.
    rate = (sum(engagements) * 2000 + total) // (2 * total) if total else None
    best = max(range(len(days)), key=lambda index: impressions[index])
    average = (2 * total + len(days)) // (2 * len(days))

    tiles = []
    if rate is not None and shown("engagement-rate"):
        tiles.append(Tile("trending-up", "engagement rate", rate, percent=True))
    if shown("daily-average"):
        tiles.append(Tile("calendar", "avg impressions / day", average))
    if shown("best-day"):
        label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
        tiles.append(Tile("trophy", label, impressions[best]))
    # Every post of the export, whether or not anyone saw it.
    posts = len(content.posts or ())
    if wanted("posts"):
        if posts:
            blocks.add("posts")
            tiles.append(Tile("file-text", "posts", posts))
        else:
            skipped.append(("posts", "no post in the export"))

    per_division = tuple(sum(impressions[index] for index in positions) for _, positions in parts)
    charts = []
    if shown("monthly-impressions"):
        charts.append(Chart("eye", f"IMPRESSIONS PER {kind.upper()}", per_division))
    per_weekday = [0] * len(WEEKDAYS)
    for day in days:
        per_weekday[day.day.weekday()] += day.impressions
    if shown("weekday-impressions"):
        charts.append(
            Chart("calendar-days", "IMPRESSIONS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
        )

    # Posts are known by their day only: no title, link or author is read.
    ranking = None
    if wanted("top-posts"):
        ranked = sorted(
            (post for post in content.posts or () if post.impressions),
            key=lambda post: (-post.impressions, -post.engagements),
        )[:MAX_POSTS]
        if ranked:
            blocks.add("top-posts")
            ranking = Ranking(
                icon="star",
                rows=tuple(
                    Ranked(
                        figures=(
                            (post.impressions, " impressions"),
                            (post.engagements, " engagements"),
                        ),
                        lead=format_date(post.created) if post.created else "\N{EM DASH}",
                    )
                    for post in ranked
                ),
                title="TOP POSTS",
            )
        else:
            skipped.append(("top-posts", "no post with impressions in the export"))

    with_counter = shown("impressions")
    footer = shown("period")
    sponsored = sum(day.sponsored for day in days)
    summary: dict[str, object] = {
        "ai_generated": False,
        "blocks": sorted(blocks),
        "bucket_kind": kind,
        "buckets": [
            {
                "engagements": engaged,
                "from": division.start.isoformat(),
                "impressions": seen,
                "to": division.end.isoformat(),
            }
            for (division, _), seen, engaged in zip(
                parts, per_division, per_engagement, strict=True
            )
        ],
        "locale": locale.code,
        "period": {"from": dates[0].isoformat(), "to": dates[-1].isoformat()},
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "source": "linkedin-page",
        "theme": options.theme,
        "tool_version": __version__,
        "totals": {
            "best_day": {"date": dates[best].isoformat(), "impressions": impressions[best]},
            "clicks": sum(day.clicks for day in days),
            "comments": sum(day.comments for day in days),
            "engagement_rate_percent": rate / 10 if rate is not None else None,
            "engagements": sum(engagements),
            "impressions": total,
            "impressions_per_day": average,
            "impressions_sponsored": sponsored,
            "posts": posts,
            "reactions": sum(day.reactions for day in days),
            "reposts": sum(day.reposts for day in days),
        },
        "weekdays": dict(zip(WEEKDAYS, per_weekday, strict=True)),
    }

    return Review(
        brand=BRAND,
        bucket_kind=kind,
        charts=tuple(charts),
        counter=Tile("eye", "impressions", total) if with_counter else None,
        curve=(
            Curve("eye", "IMPRESSIONS", tuple(itertools.accumulate(impressions)))
            if with_counter
            else None
        ),
        curves=(),
        dates=dates,
        description=options.description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
        estimate=None,
        footer=footer,
        locale=locale,
        name=options.name if "name" in blocks else None,
        overview=tuple(overview),
        photo="photo" in blocks,
        ranking=ranking,
        shares=None,
        side_last=False,
        skipped=tuple(sorted(skipped)),
        summary=summary,
        table=None,
        theme=options.theme,
        tiles=tuple(tiles),
        topics=(),
        totals=tuple(totals),
        warnings=(),
        workplace=None,
    )
