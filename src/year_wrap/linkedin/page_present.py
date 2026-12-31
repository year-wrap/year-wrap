"""Turn the content export of a LinkedIn page into the review the renderer draws."""

import itertools
from dataclasses import dataclass

from year_wrap import __version__
from year_wrap.linkedin.page_reader import Content
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Tile
from year_wrap.text import (
    DEFAULT_LOCALE,
    LOCALES,
    WEEKDAYS,
    counted,
    format_date,
    format_day_month,
)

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

    if options.name:
        blocks.add("name")
    if options.description:
        blocks.add("description")
    if options.photo:
        blocks.add("photo")

    totals = []
    for block, icon, value in (
        ("reactions", "heart", sum(day.reactions for day in days)),
        ("comments", "message-circle", sum(day.comments for day in days)),
        ("reposts", "repeat-2", sum(day.reposts for day in days)),
        ("clicks", "mouse-pointer-click", sum(day.clicks for day in days)),
    ):
        blocks.add(block)
        # The name of each block is the plural of its figure.
        totals.append(Tile(icon, counted(value, block.removesuffix("s"), block), value))

    per_engagement = tuple(sum(engagements[index] for index in positions) for _, positions in parts)
    overview = []
    blocks.add("monthly-engagements")
    overview.append(Chart("heart", f"ENGAGEMENTS PER {kind.upper()}", per_engagement))

    # Engagements per 100 impressions, in tenths of a percent, rounded half up.
    rate = (sum(engagements) * 2000 + total) // (2 * total) if total else None
    best = max(range(len(days)), key=lambda index: impressions[index])
    average = (2 * total + len(days)) // (2 * len(days))

    tiles = []
    if rate is not None:
        blocks.add("engagement-rate")
        tiles.append(Tile("trending-up", "engagement rate", rate, percent=True))
    blocks.add("daily-average")
    tiles.append(
        Tile(
            "calendar",
            counted(average, "avg impression / day", "avg impressions / day"),
            average,
        )
    )
    blocks.add("best-day")
    label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
    tiles.append(Tile("trophy", label, impressions[best]))
    # Every post of the export, whether or not anyone saw it.
    posts = len(content.posts or ())
    if posts:
        blocks.add("posts")
        tiles.append(Tile("file-text", counted(posts, "post", "posts"), posts))
    else:
        skipped.append(("posts", "no post in the export"))

    per_division = tuple(sum(impressions[index] for index in positions) for _, positions in parts)
    charts = []
    blocks.add("monthly-impressions")
    charts.append(Chart("eye", f"IMPRESSIONS PER {kind.upper()}", per_division))
    per_weekday = [0] * len(WEEKDAYS)
    for day in days:
        per_weekday[day.day.weekday()] += day.impressions
    blocks.add("weekday-impressions")
    charts.append(
        Chart("calendar-days", "IMPRESSIONS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
    )

    # Posts are known by their day only: no title, link or author is read.
    ranking = None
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
                        (
                            post.impressions,
                            counted(post.impressions, " impression", " impressions"),
                        ),
                        (
                            post.engagements,
                            counted(post.engagements, " engagement", " engagements"),
                        ),
                    ),
                    lead=format_date(post.created) if post.created else "\N{EM DASH}",
                )
                for post in ranked
            ),
            title="TOP POSTS",
        )
    else:
        skipped.append(("top-posts", "no post with impressions in the export"))

    blocks.update(("impressions", "period"))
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
        counter=Tile("eye", counted(total, "impression", "impressions"), total),
        curve=Curve("eye", "IMPRESSIONS", tuple(itertools.accumulate(impressions))),
        curves=(),
        dates=dates,
        description=options.description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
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
        totals=tuple(totals),
        warnings=(),
        workplace=None,
    )
