"""Turn the figures of a GitHub repository into the review the renderer draws."""

import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from year_wrap import __version__
from year_wrap.github.repo_reader import Project
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Shares, Tile
from year_wrap.text import DEFAULT_LOCALE, LOCALES, WEEKDAYS, counted, format_day_month

BLOCKS = (
    "active-days",
    "best-day",
    "commits",
    "contributions",
    "contributors",
    "contributors-growth",
    "description",
    "forks",
    "issues",
    "languages",
    "lines",
    "monthly-contributions",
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
    "weekday-contributions",
    "weekday-forks",
)
BRAND = "GitHub"
MAX_CONTRIBUTORS = 5
MAX_LANGUAGES = 5
SUMMARY_SCHEMA_VERSION = "2"

# How GitHub marks the account of an app.
_BOT = "[bot]"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    # Whether to name the accounts with the most commits.
    contributors: bool = False
    # Replaces the description in the file; empty for no line at all.
    description: str | None = None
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

    def per_day(days: Iterable[date] | None) -> list[int] | None:
        """How many of ``days`` fall on each day of the period."""
        return None if days is None else _per_day(days, position)

    commits = len(project.commits)
    kinds = contributions(project, dates)
    counts = [sum(day) for day in zip(*kinds.values(), strict=True)]
    total = sum(counts)
    kind, parts = divide(dates)

    blocks: set[str] = set()
    skipped: list[tuple[str, str]] = []
    absent = "not in the file; save it again with the commands in the README"

    name = options.name or project.name
    description = project.description if options.description is None else options.description
    blocks.add("name")
    if description:
        blocks.add("description")
    if options.photo:
        blocks.add("photo")

    releases = None
    if project.releases is not None:
        releases = sum(1 for day in project.releases if first <= day <= last)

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
    earlier = (project.pull_requests_merged_before, project.issues_closed_before)
    if any(figure is not None for figure in (*earlier, contributors_before)):
        blocks.add("previous-year")
    else:
        skipped.append(("previous-year", absent))

    totals = []
    new_stars = sum(stars) if stars is not None else None
    new_forks = sum(forks) if forks is not None else None
    for block, icon, one, many, value, before in (
        (
            "pull-requests",
            "git-pull-request",
            # A heading more than a unit: it keeps one form for every count.
            "PRs merged",
            "PRs merged",
            project.pull_requests_merged,
            earlier[0],
        ),
        (
            "issues",
            "circle-dot",
            "issue closed",
            "issues closed",
            project.issues_closed,
            earlier[1],
        ),
        ("releases", "tag", "release", "releases", releases, None),
        ("stars", "star", "new star", "new stars", new_stars, None),
        ("forks", "git-fork", "new fork", "new forks", new_forks, None),
    ):
        if value is None:
            skipped.append((block, absent))
        elif before is not None:
            blocks.add(block)
            totals.append(Tile(icon, counted(value, one, many), value, previous=before))
        else:
            blocks.add(block)
            totals.append(Tile(icon, counted(value, one, many), value))

    languages = _languages(project)
    shares = None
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
    joined = per_day(min(days) for days in first_days.values()) or []
    curves = []
    if stars is not None and any(stars):
        blocks.add("stars-growth")
        curves.append(Curve("star", "NEW STARS", tuple(itertools.accumulate(stars))))
    if by_login:
        blocks.add("contributors-growth")
        curves.append(Curve("users", "CONTRIBUTORS", tuple(itertools.accumulate(joined))))

    added = sum(commit.additions for commit in project.commits)
    removed = sum(commit.deletions for commit in project.commits)
    best = max(range(len(counts)), key=lambda index: counts[index])
    active = sum(1 for count in counts if count)

    tiles = []
    blocks.add("contributors")
    tiles.append(
        Tile(
            "users",
            counted(len(by_login), "contributor", "contributors"),
            len(by_login),
            previous=contributors_before,
        )
    )
    blocks.add("active-days")
    tiles.append(Tile("calendar-check", counted(active, "active day", "active days"), active))
    blocks.add("best-day")
    label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
    tiles.append(Tile("trophy", label, counts[best]))
    blocks.add("commits")
    tiles.append(Tile("git-commit-horizontal", counted(commits, "commit", "commits"), commits))
    blocks.add("lines")
    tiles.append(Tile("file-text", counted(added, "line added", "lines added"), added))

    # The bars of contributions stand under their curve, on the second screen.
    per_division = tuple(sum(counts[index] for index in positions) for _, positions in parts)
    charts = []
    overview = []
    blocks.add("monthly-contributions")
    overview.append(Chart("code-xml", f"CONTRIBUTIONS PER {kind.upper()}", per_division))
    if forks is not None and any(forks):
        blocks.add("monthly-forks")
        per_fork = tuple(sum(forks[index] for index in positions) for _, positions in parts)
        charts.append(Chart("git-fork", f"NEW FORKS PER {kind.upper()}", per_fork))
        forks_per_weekday = [0] * len(WEEKDAYS)
        for day, count in zip(dates, forks, strict=True):
            forks_per_weekday[day.weekday()] += count
        blocks.add("weekday-forks")
        charts.append(
            Chart(
                "calendar-days",
                "NEW FORKS PER WEEKDAY",
                tuple(forks_per_weekday),
                labels=WEEKDAYS,
            )
        )
    per_weekday = [0] * len(WEEKDAYS)
    for day, count in zip(dates, counts, strict=True):
        per_weekday[day.weekday()] += count
    blocks.add("weekday-contributions")
    overview.append(
        Chart("calendar-days", "CONTRIBUTIONS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
    )

    # Other people are named only when the user asks for it.
    ranking = None
    ranked = sorted(by_login.items(), key=lambda item: (-item[1], item[0]))[:MAX_CONTRIBUTORS]
    if options.contributors and ranked:
        blocks.add("top-contributors")
        ranking = Ranking(
            icon="users",
            rows=tuple(
                Ranked(figures=((count, counted(count, " commit", " commits")),), lead=login)
                for login, count in ranked
            ),
            title="TOP CONTRIBUTORS",
        )

    warnings = []
    if project.commits_stated is not None and project.commits_stated != commits:
        warnings.append(
            "the file holds fewer commits than GitHub states for the period; save it "
            "again with --paginate, as in the README"
        )
    if not project.reviews_complete:
        warnings.append(
            "the file holds only the first 100 reviews of some pull requests, so the "
            "later ones are missing from the count"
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

    blocks.update(("contributions", "period"))
    summary: dict[str, object] = {
        "ai_generated": False,
        "blocks": sorted(blocks),
        "bucket_kind": kind,
        "buckets": [
            {
                "contributions": value,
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
            "best_day": {"contributions": counts[best], "date": dates[best].isoformat()},
            "commits": commits,
            "contributions": total,
            # How many of each kind the contributions are made of.
            "contributions_by_kind": {name: sum(found) for name, found in sorted(kinds.items())},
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
        counter=Tile("code-xml", counted(total, "contribution", "contributions"), total),
        curve=Curve("code-xml", "CONTRIBUTIONS", tuple(itertools.accumulate(counts))),
        curves=tuple(curves),
        dates=dates,
        description=description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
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
        # The figures about the work go with its curve, on the second screen.
        tiles=tuple(totals),
        totals=tuple(tiles),
        warnings=tuple(warnings),
        workplace=None,
    )


def contributions(project: Project, dates: tuple[date, ...]) -> dict[str, list[int]]:
    """What people did on each of ``dates``, by kind.

    Contributions are their commits, the pull requests and issues they opened
    and the reviews they gave. Automation is left out.
    """
    position = {day: index for index, day in enumerate(dates)}
    return {
        "commits": _per_day(
            (
                commit.day
                for commit in project.commits
                if not (commit.login and commit.login.endswith(_BOT))
            ),
            position,
        ),
        "issues_opened": _per_day(project.issues, position),
        "pull_requests_opened": _per_day(project.pull_requests, position),
        "reviews": _per_day(project.reviews, position),
    }


def _per_day(days: Iterable[date], position: dict[date, int]) -> list[int]:
    """How many of ``days`` fall on each day of the period."""
    found = [0] * len(position)
    for day in days:
        if day in position:
            found[position[day]] += 1
    return found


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
    that is in an earlier year. Anything else of later days in the last year
    extends it, and so does the last day that was asked for, when the file
    says it: a repository that went quiet in the autumn still had a whole year.
    """
    days = [commit.day for commit in project.commits]
    first, last = min(days), max(days)
    others = (
        project.forks or (),
        project.issues,
        project.pull_requests,
        project.releases or (),
        project.reviews,
        project.stars or (),
    )
    later = [day for day in itertools.chain(*others) if day > last and day.year == last.year]
    last = max([last, *later])
    if project.until and project.until.year == last.year:
        last = max(last, project.until)
    if first.year == last.year:
        first = date(last.year, 1, 1)
    return tuple(first + timedelta(days=offset) for offset in range((last - first).days + 1))


def _languages(project: Project) -> tuple[tuple[str, int], ...]:
    """The top languages with their shares of the code, in tenths of a percent."""
    total = sum(size for _, size in project.languages)
    ordered = sorted(project.languages, key=lambda item: (-item[1], item[0]))
    shares = ((name, (size * 2000 + total) // (2 * total)) for name, size in ordered if size)
    return tuple((name, tenths) for name, tenths in shares if tenths)[:MAX_LANGUAGES]
