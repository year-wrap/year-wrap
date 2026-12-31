"""Turn the figures of a GitHub repository into the review the renderer draws."""

import itertools
from dataclasses import dataclass
from datetime import date, timedelta

from year_wrap import __version__
from year_wrap.github.repo_reader import Project
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Shares, Tile
from year_wrap.text import DEFAULT_LOCALE, LOCALES, WEEKDAYS, format_day_month

BLOCKS = (
    "active-days",
    "best-day",
    "commits",
    "contributors",
    "contributors-growth",
    "description",
    "forks",
    "issues",
    "languages",
    "lines",
    "monthly-commits",
    "monthly-forks",
    "name",
    "period",
    "photo",
    "previous-year",
    "pull-requests",
    "releases",
    "stars",
    "stars-growth",
    "top-contributors",
    "weekday-commits",
)
BRAND = "GitHub"
MAX_CONTRIBUTORS = 5
MAX_LANGUAGES = 5
SUMMARY_SCHEMA_VERSION = "1"

# How GitHub marks the account of an app.
_BOT = "[bot]"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    # Whether to name the accounts with the most commits.
    contributors: bool = False
    # Replaces the description in the file.
    description: str | None = None
    hidden: frozenset[str] = frozenset()
    locale: str = DEFAULT_LOCALE
    # Replaces the name in the file.
    name: str | None = None
    # Whether the user supplied a picture.
    photo: bool = False
    theme: str = "dark"


def build(project: Project, options: Options) -> Review:
    """Lay the figures of ``project`` out over the three screens."""
    locale = LOCALES[options.locale]
    dates = _period(project)
    first, last = dates[0], dates[-1]
    position = {day: index for index, day in enumerate(dates)}

    counts = [0] * len(dates)
    for commit in project.commits:
        counts[position[commit.day]] += 1
    total = sum(counts)
    kind, parts = divide(dates)

    blocks: set[str] = set()
    skipped: list[tuple[str, str]] = []
    absent = "not in the file; save it again with the commands in the README"

    def wanted(block: str) -> bool:
        return block not in options.hidden

    def shown(block: str) -> bool:
        if wanted(block):
            blocks.add(block)
        return wanted(block)

    name = options.name or project.name
    description = options.description or project.description
    shown("name")
    if description:
        shown("description")
    if options.photo:
        shown("photo")

    releases = None
    if project.releases is not None:
        releases = sum(1 for day in project.releases if first <= day <= last)

    def per_day(days: tuple[date, ...] | None) -> list[int] | None:
        """How many of ``days`` fall on each day of the period."""
        if days is None:
            return None
        found = [0] * len(dates)
        for day in days:
            if day in position:
                found[position[day]] += 1
        return found

    forks = per_day(project.forks)
    stars = per_day(project.stars)

    # Contributors of the same days a year earlier.
    contributors_before = None
    if project.commits_before is not None:
        contributors_before = len(
            {
                commit.login
                for commit in project.commits_before
                if commit.login
                and not commit.login.endswith(_BOT)
                and _year_before(first) <= commit.day <= _year_before(last)
            }
        )
    # The figures of the year before are drawn as a change, where the file has them.
    compared = wanted("previous-year")
    earlier = (project.pull_requests_merged_before, project.issues_closed_before)
    if compared:
        if any(figure is not None for figure in (*earlier, contributors_before)):
            blocks.add("previous-year")
        else:
            skipped.append(("previous-year", absent))

    totals = []
    for block, icon, label, value, before in (
        (
            "pull-requests",
            "git-pull-request",
            "PRs merged",
            project.pull_requests_merged,
            earlier[0],
        ),
        ("issues", "circle-dot", "issues closed", project.issues_closed, earlier[1]),
        ("releases", "tag", "releases", releases, None),
        ("stars", "star", "new stars", sum(stars) if stars is not None else None, None),
        ("forks", "git-fork", "new forks", sum(forks) if forks is not None else None, None),
    ):
        if not wanted(block):
            continue
        if value is None:
            skipped.append((block, absent))
        elif compared and before is not None:
            blocks.add(block)
            totals.append(Tile(icon, label, value, previous=before))
        else:
            blocks.add(block)
            totals.append(Tile(icon, label, value))

    languages = _languages(project)
    shares = None
    if wanted("languages"):
        if languages:
            blocks.add("languages")
            shares = Shares("braces", languages, "TOP LANGUAGES")
        else:
            skipped.append(("languages", absent))

    # Contributors are the accounts of people: automation is left out.
    by_login: dict[str, int] = {}
    first_days: dict[str, list[date]] = {}
    for commit in project.commits:
        if commit.login and not commit.login.endswith(_BOT):
            by_login[commit.login] = by_login.get(commit.login, 0) + 1
            first_days.setdefault(commit.login, []).append(commit.day)
    # A contributor joins the count on the day of their first commit in the
    # period. The file does not say who committed before it.
    joined = per_day(tuple(min(days) for days in first_days.values())) or []
    curves = []
    if stars is not None and any(stars) and shown("stars-growth"):
        curves.append(Curve("star", "NEW STARS", tuple(itertools.accumulate(stars))))
    if by_login and shown("contributors-growth"):
        curves.append(Curve("users", "CONTRIBUTORS", tuple(itertools.accumulate(joined))))

    added = sum(commit.additions for commit in project.commits)
    removed = sum(commit.deletions for commit in project.commits)
    best = max(range(len(counts)), key=lambda index: counts[index])
    active = sum(1 for count in counts if count)

    tiles = []
    if shown("contributors"):
        before = contributors_before if compared else None
        tiles.append(Tile("users", "contributors", len(by_login), previous=before))
    if shown("active-days"):
        tiles.append(Tile("calendar-check", "active days", active))
    if shown("lines"):
        tiles.append(Tile("code-xml", "lines added", added))
    if shown("best-day"):
        label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
        tiles.append(Tile("trophy", label, counts[best]))

    # The bars of commits stand under their curve, on the second screen.
    per_division = tuple(sum(counts[index] for index in positions) for _, positions in parts)
    charts = []
    overview = []
    if shown("monthly-commits"):
        overview.append(Chart("git-commit-horizontal", f"COMMITS PER {kind.upper()}", per_division))
    if forks is not None and any(forks) and shown("monthly-forks"):
        per_fork = tuple(sum(forks[index] for index in positions) for _, positions in parts)
        charts.append(Chart("git-fork", f"NEW FORKS PER {kind.upper()}", per_fork))
    per_weekday = [0] * len(WEEKDAYS)
    for day, count in zip(dates, counts, strict=True):
        per_weekday[day.weekday()] += count
    if shown("weekday-commits"):
        overview.append(
            Chart("calendar-days", "COMMITS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
        )

    # Other people are named only when the user asks for it.
    ranking = None
    ranked = sorted(by_login.items(), key=lambda item: (-item[1], item[0]))[:MAX_CONTRIBUTORS]
    if options.contributors and ranked and shown("top-contributors"):
        ranking = Ranking(
            icon="users",
            rows=tuple(
                Ranked(figures=((count, " commits"),), lead=login) for login, count in ranked
            ),
            title="TOP CONTRIBUTORS",
        )

    warnings = []
    if project.commits_stated is not None and project.commits_stated != len(project.commits):
        warnings.append(
            "the file holds fewer commits than GitHub states for the period; save it "
            "again with --paginate, as in the README"
        )
    # The list is complete when it reaches back past the start of the period.
    if (
        "releases" in blocks
        and project.releases_full
        and min(project.releases or (first,)) >= first
    ):
        warnings.append(
            "the file lists only the latest 100 releases, so older ones of the period "
            "may be missing from the count"
        )

    with_counter = shown("commits")
    footer = shown("period")
    summary: dict[str, object] = {
        "ai_generated": False,
        "blocks": sorted(blocks),
        "bucket_kind": kind,
        "buckets": [
            {
                "commits": value,
                "from": division.start.isoformat(),
                "to": division.end.isoformat(),
            }
            for (division, _), value in zip(parts, per_division, strict=True)
        ],
        "languages": [{"name": label, "share_percent": tenths / 10} for label, tenths in languages],
        "locale": locale.code,
        "period": {"from": first.isoformat(), "to": last.isoformat()},
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "source": "github-repository",
        "theme": options.theme,
        "tool_version": __version__,
        "top_contributors": (
            [{"commits": count, "login": login} for login, count in ranked]
            if ranking is not None
            else []
        ),
        "totals": {
            "active_days": active,
            "best_day": {"commits": counts[best], "date": dates[best].isoformat()},
            "commits": total,
            "contributors": len(by_login),
            "contributors_previous": contributors_before,
            "issues_closed": project.issues_closed,
            "issues_closed_previous": project.issues_closed_before,
            "lines_added": added,
            "lines_removed": removed,
            "new_forks": sum(forks) if forks is not None else None,
            "new_stars": sum(stars) if stars is not None else None,
            "pull_requests_merged": project.pull_requests_merged,
            "pull_requests_merged_previous": project.pull_requests_merged_before,
            "releases": releases,
        },
        "weekdays": dict(zip(WEEKDAYS, per_weekday, strict=True)),
    }

    return Review(
        brand=BRAND,
        bucket_kind=kind,
        charts=tuple(charts),
        counter=Tile("git-commit-horizontal", "commits", total) if with_counter else None,
        curve=(
            Curve("git-commit-horizontal", "COMMITS", tuple(itertools.accumulate(counts)))
            if with_counter
            else None
        ),
        curves=tuple(curves),
        dates=dates,
        description=description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
        estimate=None,
        footer=footer,
        locale=locale,
        name=name if "name" in blocks else None,
        overview=tuple(overview),
        photo="photo" in blocks,
        ranking=ranking,
        shares=shares,
        side_last=True,
        skipped=tuple(sorted(skipped)),
        summary=summary,
        table=None,
        theme=options.theme,
        # The figures about commits go with the commits, on the second screen.
        tiles=tuple(totals),
        topics=(),
        totals=tuple(tiles),
        warnings=tuple(warnings),
        workplace=None,
    )


def _year_before(day: date) -> date:
    """The same day a year earlier; 28 February for a leap day."""
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(day=28, year=day.year - 1)


def _period(project: Project) -> tuple[date, ...]:
    """Every day of the period the file covers.

    GitHub does not write the dates of the query into its answer, so they are
    taken from the commits: the period ends on the day of the last commit and
    starts on 1 January of that year, or on the day of the first commit when
    that is in an earlier year. Stars, forks and releases of later days in the last
    year extend it.
    """
    days = [commit.day for commit in project.commits]
    first, last = min(days), max(days)
    later = [
        day
        for day in (*(project.forks or ()), *(project.releases or ()), *(project.stars or ()))
        if day > last and day.year == last.year
    ]
    last = max([last, *later])
    if first.year == last.year:
        first = date(last.year, 1, 1)
    return tuple(first + timedelta(days=offset) for offset in range((last - first).days + 1))


def _languages(project: Project) -> tuple[tuple[str, int], ...]:
    """The top languages with their shares of the code, in tenths of a percent."""
    total = sum(size for _, size in project.languages)
    ordered = sorted(project.languages, key=lambda item: (-item[1], item[0]))
    shares = ((name, (size * 2000 + total) // (2 * total)) for name, size in ordered if size)
    return tuple((name, tenths) for name, tenths in shares if tenths)[:MAX_LANGUAGES]
