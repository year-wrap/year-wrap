"""The opt-in JSON summary of a LinkedIn review."""

from year_wrap import __version__
from year_wrap.linkedin.aggregate import Report
from year_wrap.text import WEEKDAYS

SUMMARY_SCHEMA_VERSION = "1"


def build(report: Report) -> dict[str, object]:
    """Describe what the card shows.

    The summary has no timestamp, path, hostname, username or post URL, and
    only the totals of blocks that were drawn.
    """
    totals: dict[str, object] = {}
    if "best-day" in report.blocks:
        day, impressions = report.best_day
        totals["best_day"] = {"date": day.isoformat(), "impressions": impressions}
    if "daily-average" in report.blocks:
        totals["daily_average_impressions"] = report.daily_average
    if "engagement-rate" in report.blocks and report.engagement_rate_tenths is not None:
        totals["engagement_rate_percent"] = report.engagement_rate_tenths / 10
    if "engagements" in report.blocks:
        totals["engagements"] = report.engagements
    if "impressions" in report.blocks:
        totals["impressions"] = report.impressions
    if "reached" in report.blocks and report.members_reached is not None:
        totals["members_reached"] = report.members_reached
    if "followers" in report.blocks and report.new_followers is not None:
        totals["new_followers"] = report.new_followers

    with_engagements = "monthly-engagements" in report.blocks
    with_followers = "monthly-followers" in report.blocks
    with_impressions = "monthly-impressions" in report.blocks or "impressions" in report.blocks
    buckets: list[dict[str, object]] = []
    if with_engagements or with_followers or with_impressions:
        for bucket in report.buckets:
            entry: dict[str, object] = {
                "from": bucket.start.isoformat(),
                "to": bucket.end.isoformat(),
            }
            if with_engagements:
                entry["engagements"] = bucket.engagements
            if with_impressions:
                entry["impressions"] = bucket.impressions
            if with_followers and bucket.new_followers is not None:
                entry["new_followers"] = bucket.new_followers
            buckets.append(entry)
    summary: dict[str, object] = {
        "ai_generated": False,
        "blocks": list(report.blocks),
        "bucket_kind": report.bucket_kind,
        "buckets": buckets,
        "locale": report.locale.code,
        "period": {"from": report.period[0].isoformat(), "to": report.period[1].isoformat()},
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "theme": report.theme,
        "tool_version": __version__,
        "totals": totals,
    }
    if "weekday-impressions" in report.blocks:
        summary["weekdays"] = dict(zip(WEEKDAYS, report.weekday_impressions, strict=True))
    return summary
