"""Turn a LinkedIn report into the review the renderer draws."""

import itertools

from year_wrap.linkedin import summary
from year_wrap.linkedin.aggregate import Report
from year_wrap.review import (
    Chart,
    Curve,
    Division,
    Ranked,
    Ranking,
    Review,
    Table,
    Tile,
)
from year_wrap.text import (
    WEEKDAYS,
    counted,
    format_date,
    format_day_month,
    format_share,
)

BRAND = "LinkedIn"
DEMOGRAPHIC_LABELS = {
    "companies": "Top company",
    "company_size": "Top company size",
    "industries": "Top industry",
    "job_titles": "Top job title",
    "locations": "Top location",
    "seniority": "Top seniority",
}
# The heading of the demographics block, by what the sheet describes.
DEMOGRAPHIC_HEADINGS = {
    None: "AUDIENCE",
    "audience": "YOUR FOLLOWERS",
    "content": "WHO SAW YOUR POSTS",
}


def present(report: Report) -> Review:
    """Lay the figures of ``report`` out over the three screens."""
    blocks = set(report.blocks)
    locale = report.locale
    per = f"PER {report.bucket_kind.upper()}"

    totals = []
    if "followers" in blocks and report.new_followers is not None:
        totals.append(
            Tile(
                "user-plus",
                counted(report.new_followers, "new follower", "new followers"),
                report.new_followers,
            )
        )
    if "engagements" in blocks:
        totals.append(
            Tile(
                "heart",
                counted(report.engagements, "engagement", "engagements"),
                report.engagements,
            )
        )
    if "reached" in blocks and report.members_reached is not None:
        totals.append(
            Tile(
                "target",
                counted(report.members_reached, "member reached", "members reached"),
                report.members_reached,
            )
        )

    tiles = []
    if "engagement-rate" in blocks and report.engagement_rate_tenths is not None:
        tiles.append(
            Tile("trending-up", "engagement rate", report.engagement_rate_tenths, percent=True)
        )
    if "daily-average" in blocks:
        # An average over every day of the period, and labeled as one.
        tiles.append(
            Tile(
                "calendar",
                counted(report.daily_average, "avg impression / day", "avg impressions / day"),
                report.daily_average,
            )
        )
    if "best-day" in blocks:
        day, impressions = report.best_day
        label = f"best day \N{MIDDLE DOT} {format_day_month(day)}"
        tiles.append(Tile("trophy", label, impressions))

    overview = []
    if "monthly-followers" in blocks:
        values = tuple(bucket.new_followers or 0 for bucket in report.buckets)
        overview.append(Chart("user-plus", f"NEW FOLLOWERS {per}", values))
    if "monthly-engagements" in blocks:
        values = tuple(bucket.engagements for bucket in report.buckets)
        overview.append(Chart("heart", f"ENGAGEMENTS {per}", values))

    charts = []
    if "monthly-impressions" in blocks:
        values = tuple(bucket.impressions for bucket in report.buckets)
        charts.append(Chart("eye", f"IMPRESSIONS {per}", values))
    if "weekday-impressions" in blocks:
        charts.append(
            Chart(
                "calendar-days",
                "IMPRESSIONS PER WEEKDAY",
                report.weekday_impressions,
                labels=WEEKDAYS,
            )
        )

    ranking = None
    if "top-posts" in blocks:
        rows = []
        for post in report.posts:
            seen = post.impressions or 0
            # The export has no engagements for a post that is only in its table
            # of impressions. The row keeps its second figure, as zero.
            engaged = post.engagements or 0
            figures = (
                (seen, counted(seen, " impression", " impressions")),
                (engaged, counted(engaged, " engagement", " engagements")),
            )
            lead = format_date(post.published) if post.published else "\N{EM DASH}"
            rows.append(Ranked(figures=figures, lead=lead))
        ranking = Ranking(icon="star", rows=tuple(rows), title="TOP POSTS")

    table = None
    if "demographics" in blocks:
        table = Table(
            icon="users",
            rows=tuple(
                (DEMOGRAPHIC_LABELS[row.category], row.value, format_share(row.share, locale))
                for row in report.demographics
            ),
            title=DEMOGRAPHIC_HEADINGS[report.demographics_kind],
        )

    return Review(
        brand=BRAND,
        bucket_kind=report.bucket_kind,
        charts=tuple(charts),
        counter=(
            Tile(
                "eye", counted(report.impressions, "impression", "impressions"), report.impressions
            )
            if "impressions" in blocks
            else None
        ),
        curve=(
            Curve(
                "eye",
                "IMPRESSIONS",
                tuple(itertools.accumulate(day[1] for day in report.daily)),
            )
            if "impressions" in blocks
            else None
        ),
        curves=(),
        dates=tuple(day[0] for day in report.daily),
        description=report.description if "description" in blocks else None,
        divisions=tuple(
            Division(end=bucket.end, label=bucket.label, start=bucket.start)
            for bucket in report.buckets
        ),
        locale=locale,
        name=report.name if "name" in blocks else None,
        overview=tuple(overview),
        photo="photo" in blocks,
        ranking=ranking,
        shares=None,
        side_last=False,
        skipped=report.skipped,
        summary=summary.build(report),
        table=table,
        theme=report.theme,
        tiles=tuple(tiles),
        totals=tuple(totals),
        warnings=report.warnings,
        workplace=None,
    )
