"""Turn GitHub contributions into the review the renderer draws."""

import itertools
from dataclasses import dataclass

from year_wrap import __version__
from year_wrap.github.reader import Contributions
from year_wrap.periods import divide
from year_wrap.review import Chart, Curve, Ranked, Ranking, Review, Shares, Tile
from year_wrap.text import DEFAULT_LOCALE, LOCALES, WEEKDAYS, counted, format_day_month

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
    "reviews",
    "streak",
    "top-repositories",
    "weekday-contributions",
    "workplace",
)
BRAND = "GitHub"
MAX_LANGUAGES = 5
MAX_REPOSITORIES = 3
# The parts a contribution is divided into, to share it among languages.
_PARTS = 1_000_000
SUMMARY_SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    # Replaces the bio in the file; empty for no line at all.
    description: str | None = None
    locale: str = DEFAULT_LOCALE
    # Replaces the name in the file.
    name: str | None = None
    # Whether the user supplied a profile photo.
    photo: bool = False
    theme: str = "dark"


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

    # The name and the bio come from the file unless the user typed others.
    name = options.name or contributions.name or contributions.login
    description = contributions.bio if options.description is None else options.description
    if name:
        blocks.add("name")
    if description:
        blocks.add("description")
    if contributions.company:
        blocks.add("workplace")
    if options.photo:
        blocks.add("photo")

    totals = []
    for block, icon, one, many, value in (
        # The pull requests fill the first row and the rest the second. Their
        # labels are headings more than units: one form for every count.
        ("reviews", "message-square-code", "PRs reviewed", "PRs reviewed", contributions.reviews),
        (
            "pull-requests",
            "git-pull-request",
            "PRs opened",
            "PRs opened",
            contributions.pull_requests,
        ),
        (
            "pull-requests-merged",
            "git-merge",
            "PRs merged",
            "PRs merged",
            contributions.pull_requests_merged,
        ),
        ("commits", "git-commit-horizontal", "commit", "commits", contributions.commits),
        ("issues", "circle-dot", "issue", "issues", contributions.issues),
    ):
        if value is None:
            skipped.append((block, absent))
        else:
            blocks.add(block)
            totals.append(Tile(icon, counted(value, one, many), value))

    # Private contributions GitHub counts and tells nothing else of. They are
    # in none of the figures above. Only this number exists: no names.
    if contributions.restricted:
        blocks.add("private")
        totals.append(Tile("lock", "private", contributions.restricted))

    streak = longest = 0
    for count in counts:
        streak = streak + 1 if count else 0
        longest = max(longest, streak)
    best = max(range(len(counts)), key=lambda position: counts[position])
    active = sum(1 for count in counts if count)

    tiles = []
    blocks.add("active-days")
    tiles.append(Tile("calendar-check", counted(active, "active day", "active days"), active))
    blocks.add("streak")
    tiles.append(Tile("flame", "day streak", longest))
    blocks.add("best-day")
    label = f"best day \N{MIDDLE DOT} {format_day_month(dates[best])}"
    tiles.append(Tile("trophy", label, counts[best]))
    blocks.add("repositories")
    contributed = contributions.repositories_contributed
    tiles.append(Tile("book", counted(contributed, "repository", "repositories"), contributed))

    per_division = tuple(sum(counts[position] for position in positions) for _, positions in parts)
    charts = []
    blocks.add("monthly-contributions")
    charts.append(Chart("code-xml", f"CONTRIBUTIONS PER {kind.upper()}", per_division))

    per_weekday = [0] * len(WEEKDAYS)
    for day, count in contributions.days:
        per_weekday[day.weekday()] += count
    blocks.add("weekday-contributions")
    charts.append(
        Chart("calendar-days", "CONTRIBUTIONS PER WEEKDAY", tuple(per_weekday), labels=WEEKDAYS)
    )

    languages = _languages(contributions)
    shares = None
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
                Ranked(
                    figures=(
                        (
                            repo.contributions,
                            counted(repo.contributions, " contribution", " contributions"),
                        ),
                    ),
                    lead=repo.name,
                )
                for repo in public[:MAX_REPOSITORIES]
            ),
            title="TOP REPOSITORIES",
        )
    else:
        skipped.append(("top-repositories", "no public repository with contributions in the file"))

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
        counter=Tile("code-xml", counted(total, "contribution", "contributions"), total),
        curve=Curve("code-xml", "CONTRIBUTIONS", tuple(itertools.accumulate(counts))),
        curves=(),
        dates=dates,
        description=description if "description" in blocks else None,
        divisions=tuple(division for division, _ in parts),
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
        totals=tuple(totals),
        warnings=tuple(warnings),
        workplace=contributions.company if "workplace" in blocks else None,
    )


def _languages(contributions: Contributions) -> tuple[tuple[str, int], ...]:
    """The top languages with their shares, in tenths of a percent.

    The contributions to a repository count for its first languages, each in
    proportion to its bytes of code there. Private repositories count too: a
    language names none of them. Repositories without a language are left out
    of the whole.
    """
    counts: dict[str, int] = {}
    for repository in contributions.repositories:
        size = sum(part for _, part in repository.languages)
        for language, part in repository.languages:
            # Whole numbers only: a contribution is counted in millionths.
            weight = repository.contributions * _PARTS * part // size
            counts[language] = counts.get(language, 0) + weight
    total = sum(counts.values())
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shares = ((name, (count * 2000 + total) // (2 * total)) for name, count in ordered if count)
    return tuple((name, tenths) for name, tenths in shares if tenths)[:MAX_LANGUAGES]
