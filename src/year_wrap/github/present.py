"""Turn GitHub contributions into the review the renderer draws."""

import itertools
from dataclasses import dataclass

from year_wrap import __version__
from year_wrap.github.reader import Contributions
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Shares, Tile
from year_wrap.text import DEFAULT_LOCALE, LOCALES, WEEKDAYS, format_day_month

BLOCKS = (
    "active-days",
    "best-day",
    "commits",
    "contributions",
    "description",
    "issues",
    "languages",
    "monthly-contributions",
    "name",
    "period",
    "photo",
    "private",
    "pull-requests",
    "pull-requests-merged",
    "repositories",
    "repositories-created",
    "reviews",
    "streak",
    "top-repositories",
    "topics",
    "weekday-contributions",
    "workplace",
)
BRAND = "GitHub"
MAX_LANGUAGES = 5
MAX_REPOSITORIES = 3
SUMMARY_SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    # Replaces the bio in the file.
    description: str | None = None
    hidden: frozenset[str] = frozenset()
    locale: str = DEFAULT_LOCALE
    # Replaces the name in the file.
    name: str | None = None
    # Whether the user supplied a profile photo.
    photo: bool = False
    theme: str = "dark"
    topics: tuple[str, ...] = ()


def build(contributions: Contributions, options: Options) -> Review:
    """Lay the figures of ``contributions`` out over the three screens."""
    locale = LOCALES[options.locale]
    dates = tuple(day for day, _ in contributions.days)
    counts = [count for _, count in contributions.days]
    total = sum(counts)
    kind, parts = divide(dates)

    blocks: set[str] = set()
    skipped: list[tuple[str, str]] = []
    absent = "not in the file; save it again with the command in the README"

    def wanted(block: str) -> bool:
        return block not in options.hidden

    def shown(block: str) -> bool:
        if wanted(block):
            blocks.add(block)
        return wanted(block)

    # The name and the bio come from the file unless the user typed others.
    name = options.name or contributions.name or contributions.login
    description = options.description or contributions.bio
    if name:
        shown("name")
    if description:
        shown("description")
    if contributions.company:
        shown("workplace")
    if options.photo:
        shown("photo")
    if options.topics:
        shown("topics")

    totals = []
    for block, icon, label, value in (
        ("commits", "git-commit-horizontal", "commits", contributions.commits),
        ("pull-requests", "git-pull-request", "pull requests", contributions.pull_requests),
        (
            "pull-requests-merged",
            "git-merge",
            "PRs merged",
            contributions.pull_requests_merged,
        ),
        ("issues", "circle-dot", "issues", contributions.issues),
        ("reviews", "message-square-code", "reviews", contributions.reviews),
    ):
        if value is None:
            if wanted(block):
                skipped.append((block, absent))
        elif shown(block):
            totals.append(Tile(icon, label, value))

    # Private contributions GitHub counts and tells nothing else of. They are
    # in none of the figures above. Only this number exists: no names.
    if contributions.restricted and shown("private"):
        totals.append(Tile("lock", "private", contributions.restricted))

    streak = longest = 0
    for count in counts:
        streak = streak + 1 if count else 0
        longest = max(longest, streak)
    best = max(range(len(counts)), key=lambda position: counts[position])
    active = sum(1 for count in counts if count)

    tiles = []
    if shown("active-days"):
        tiles.append(Tile("calendar-check", "active days", active))
    if shown("streak"):
        tiles.append(Tile("flame", "day streak", longest))
    if shown("repositories"):
        tiles.append(Tile("book", "repositories", contributions.repositories_contributed))
    if contributions.repositories_created is None:
        if wanted("repositories-created"):
            skipped.append(("repositories-created", absent))
    elif shown("repositories-created"):
        tiles.append(Tile("book-plus", "repos created", contributions.repositories_created))
    if shown("best-day"):
        label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
        tiles.append(Tile("trophy", label, counts[best]))

    per_division = tuple(sum(counts[position] for position in positions) for _, positions in parts)
    charts = []
    if shown("monthly-contributions"):
        charts.append(Chart("code-xml", f"CONTRIBUTIONS PER {kind.upper()}", per_division))

    per_weekday = [0] * len(WEEKDAYS)
    for day, count in contributions.days:
        per_weekday[day.weekday()] += count
    if shown("weekday-contributions"):
        charts.append(
            Chart("calendar-days", "CONTRIBUTIONS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
        )

    languages = _languages(contributions)
    shares = None
    if wanted("languages"):
        if languages:
            blocks.add("languages")
            shares = Shares("braces", languages, "TOP LANGUAGES")
        else:
            skipped.append(
                (
                    "languages",
                    "none in the file; one saved with the current command in the README has them",
                )
            )

    ranking = None
    if wanted("top-repositories"):
        # A private repository is never named. Its contributions still count above.
        public = [
            repo for repo in contributions.repositories if not repo.private and repo.contributions
        ]
        public.sort(key=lambda repo: (-repo.contributions, repo.name))
        if public:
            blocks.add("top-repositories")
            ranking = Ranking(
                icon="book",
                rows=tuple(
                    Ranked(figures=((repo.contributions, " contributions"),), lead=repo.name)
                    for repo in public[:MAX_REPOSITORIES]
                ),
                title="TOP REPOSITORIES",
            )
        else:
            skipped.append(
                ("top-repositories", "no public repository with contributions in the file")
            )

    warnings = []
    if contributions.calendar_total is not None and contributions.calendar_total != total:
        warnings.append(
            "the total stated for the calendar differs from the sum of its days; the "
            "card uses the sum of the days"
        )

    if ranking is not None and not contributions.repositories_complete:
        warnings.append(
            "the file does not list every kind of contribution per repository, so the top "
            "repositories are undercounted; save it again with the command in the README"
        )

    with_counter = shown("contributions")
    footer = shown("period")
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
        "languages": [{"name": name, "share_percent": tenths / 10} for name, tenths in languages],
        "locale": locale.code,
        "period": {"from": dates[0].isoformat(), "to": dates[-1].isoformat()},
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "source": "github",
        "theme": options.theme,
        "tool_version": __version__,
        "totals": {
            "active_days": active,
            "best_day": {"contributions": counts[best], "date": dates[best].isoformat()},
            "commits": contributions.commits,
            "contributions": total,
            "issues": contributions.issues,
            "longest_streak_days": longest,
            "private": contributions.restricted,
            "pull_requests": contributions.pull_requests,
            "pull_requests_merged": contributions.pull_requests_merged,
            "repositories": contributions.repositories_contributed,
            "repositories_created": contributions.repositories_created,
            "reviews": contributions.reviews,
        },
        "weekdays": dict(zip(WEEKDAYS, per_weekday, strict=True)),
    }

    return Review(
        brand=BRAND,
        bucket_kind=kind,
        charts=tuple(charts),
        counter=Tile("code-xml", "contributions", total) if with_counter else None,
        curve=(
            Curve("code-xml", "CONTRIBUTIONS", tuple(itertools.accumulate(counts)))
            if with_counter
            else None
        ),
        curves=(),
        dates=dates,
        description=description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
        estimate=None,
        footer=footer,
        locale=locale,
        name=name if "name" in blocks else None,
        overview=(),
        photo="photo" in blocks,
        ranking=ranking,
        shares=shares,
        side_last=False,
        skipped=tuple(sorted(skipped)),
        summary=summary,
        table=None,
        theme=options.theme,
        tiles=tuple(tiles),
        topics=options.topics if "topics" in blocks else (),
        totals=tuple(totals),
        warnings=tuple(warnings),
        workplace=contributions.company if "workplace" in blocks else None,
    )


def _languages(contributions: Contributions) -> tuple[tuple[str, int], ...]:
    """The top languages with their shares, in tenths of a percent.

    Every contribution to a repository counts for the main language of that
    repository. Private repositories count too: a language names none of them.
    Repositories without a language are left out of the whole.
    """
    counts: dict[str, int] = {}
    for repository in contributions.repositories:
        if repository.language:
            counts[repository.language] = (
                counts.get(repository.language, 0) + repository.contributions
            )
    total = sum(counts.values())
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shares = ((name, (count * 2000 + total) // (2 * total)) for name, count in ordered if count)
    return tuple((name, tenths) for name, tenths in shares if tenths)[:MAX_LANGUAGES]
