"""Turn the figures of a GitHub organization into the review the renderer draws.

The public repositories are added up into one and laid out as a repository
is. The card then counts them, and lists those with the most contributions.
"""

import dataclasses
import itertools
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from year_wrap.github import repo_present
from year_wrap.github.org_reader import Organization
from year_wrap.github.repo_reader import Project
from year_wrap.review import Curve, Ranked, Ranking, Review, Shares, Tile
from year_wrap.text import DEFAULT_LOCALE, counted

BLOCKS = tuple(
    sorted(
        {
            *repo_present.BLOCKS,
            "forks-growth",
            "repositories",
            "repositories-growth",
            "top-repositories",
        }
        - {"monthly-forks", "top-contributors", "weekday-forks"},
    )
)
MAX_REPOSITORIES = 5
# The parts a contribution is divided into, to share it among languages.
_PARTS = 1_000_000
SUMMARY_SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Options:
    """What the user asked for."""

    # Replaces the description in the file; empty for no line at all.
    description: str | None = None
    locale: str = DEFAULT_LOCALE
    # Replaces the name in the file.
    name: str | None = None
    # Whether the user supplied a picture.
    photo: bool = False
    theme: str = "dark"


def build(organization: Organization, options: Options) -> Review:
    """Lay the figures of ``organization`` out over the three screens."""
    whole = _whole(organization)
    review = repo_present.build(
        whole,
        repo_present.Options(
            description=options.description,
            locale=options.locale,
            name=options.name,
            photo=options.photo,
            theme=options.theme,
        ),
    )
    first = review.period[0]

    # A repository counts when people did something in it in the period.
    active = {
        project.name: sum(map(sum, repo_present.contributions(project, review.dates).values()))
        for project in organization.repositories
    }
    active = {name: count for name, count in active.items() if count}
    blocks = {*review.summary["blocks"], "repositories"}  # type: ignore[misc]
    blocks -= {"monthly-forks", "weekday-forks"}

    languages = _languages(organization, active)
    shares = Shares("braces", languages, "TOP LANGUAGES") if languages else None
    if shares is None:
        blocks.discard("languages")

    # New forks are drawn as they added up, between the stars and the
    # contributors, and not per month and per weekday as those of a repository.
    curves = list(review.curves)
    position = {day: index for index, day in enumerate(review.dates)}
    forks = repo_present._per_day(whole.forks or (), position)
    if any(forks):
        blocks.add("forks-growth")
        grown = Curve("git-fork", "NEW FORKS", tuple(itertools.accumulate(forks)))
        curves.insert(sum(curve.label == "NEW STARS" for curve in curves), grown)
    # The repositories that were made in the period, as they added up: drawn
    # even when there are none, so that the four curves stand two by two, the
    # stars and the forks above the repositories and the contributors.
    made = repo_present._per_day(
        (project.created for project in organization.repositories if project.created), position
    )
    blocks.add("repositories-growth")
    curves.insert(
        sum(curve.label != "CONTRIBUTORS" for curve in curves),
        Curve("book", "NEW REPOSITORIES", tuple(itertools.accumulate(made))),
    )
    tile = Tile("book", counted(len(active), "repository", "repositories"), len(active))

    skipped = list(review.skipped)
    ranking = None
    ranked = sorted(active.items(), key=lambda item: (-item[1], item[0]))[:MAX_REPOSITORIES]
    if ranked:
        blocks.add("top-repositories")
        ranking = Ranking(
            icon="book",
            rows=tuple(
                Ranked(
                    figures=((count, counted(count, " contribution", " contributions")),),
                    # The owner is the name on the card.
                    lead=name.partition("/")[2] or name,
                )
                for name, count in ranked
            ),
            title="TOP REPOSITORIES",
        )
    else:
        skipped.append(("top-repositories", "no repository with contributions in the file"))

    # The same days a year earlier, for the figures the file reaches back for.
    start, end = (repo_present._year_before(day) for day in review.period)

    def before(days: Iterable[date] | None) -> int | None:
        return None if days is None else sum(start <= day <= end for day in days)

    reaching = organization.since is not None and organization.since <= start
    earlier = {
        "commits": before(
            None if whole.commits_before is None else (c.day for c in whole.commits_before)
        ),
        "new_forks": before(whole.forks) if reaching else None,
        "new_repositories": (
            before(project.created for project in organization.repositories if project.created)
            if reaching
            else None
        ),
        "new_stars": before(whole.stars) if reaching else None,
        # The list of each repository is whole when it is short, or reaches
        # back past the start of those days.
        "releases": (
            before(whole.releases)
            if all(
                not project.releases_full or min(project.releases or (start,)) < start
                for project in organization.repositories
            )
            else None
        ),
    }
    icons = {
        "git-commit-horizontal": "commits",
        "git-fork": "new_forks",
        "star": "new_stars",
        "tag": "releases",
    }

    def compared(tiles: Iterable[Tile]) -> tuple[Tile, ...]:
        return tuple(
            dataclasses.replace(tile, previous=earlier[icons[tile.icon]])
            if tile.icon in icons
            else tile
            for tile in tiles
        )

    warnings = list(review.warnings)
    # The list of a repository is complete when it reaches back past the start
    # of the period.
    if any(
        project.releases_full and min(project.releases or (first,)) >= first
        for project in organization.repositories
    ):
        warnings.append(
            "the file lists only the latest 100 releases of some repositories, so older "
            "ones of the period may be missing from the count"
        )

    summary = {key: value for key, value in review.summary.items() if key != "top_contributors"} | {
        "blocks": sorted(blocks),
        "languages": [{"name": label, "share_percent": tenths / 10} for label, tenths in languages],
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "source": "github-organization",
        "top_repositories": [{"contributions": count, "name": name} for name, count in ranked],
        "totals": {
            **review.summary["totals"],  # type: ignore[dict-item]
            **{f"{figure}_previous": value for figure, value in earlier.items()},
            "new_repositories": sum(made),
            "repositories": len(active),
        },
    }
    return dataclasses.replace(
        review,
        charts=(),
        curves=tuple(curves),
        ranking=ranking,
        # The repositories come before the languages of their code.
        ranking_first=True,
        shares=shares,
        skipped=tuple(sorted(skipped)),
        summary=dict(sorted(summary.items())),
        tiles=compared(review.tiles),
        totals=(tile, *compared(review.totals)),
        warnings=tuple(warnings),
    )


def _languages(organization: Organization, active: dict[str, int]) -> tuple[tuple[str, int], ...]:
    """The top languages with their shares, in tenths of a percent.

    The languages are those of the work of the period, not of all the code
    there is: the contributions to a repository count for its languages, each
    in proportion to its bytes of code there. A large repository that nobody
    touched then counts for nothing. Repositories without a language are left
    out of the whole.
    """
    counts: dict[str, int] = {}
    for project in organization.repositories:
        size = sum(part for _, part in project.languages)
        for language, part in project.languages:
            if size:
                # Whole numbers only: a contribution is counted in millionths.
                weight = active.get(project.name, 0) * _PARTS * part // size
                counts[language] = counts.get(language, 0) + weight
    total = sum(counts.values())
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shares = ((name, (count * 2000 + total) // (2 * total)) for name, count in ordered if count)
    return tuple((name, tenths) for name, tenths in shares if tenths)[: repo_present.MAX_LANGUAGES]


def _whole(organization: Organization) -> Project:
    """The repositories of ``organization`` as one."""
    projects = organization.repositories

    def joined[Item](
        listed: Callable[[Project], Iterable[Item] | None],
    ) -> tuple[Item, ...] | None:
        """Every entry of a list some files lack, or None when all of them do."""
        found = [entries for entries in map(listed, projects) if entries is not None]
        return tuple(itertools.chain.from_iterable(found)) if found else None

    def added(figure: Callable[[Project], int | None]) -> int | None:
        found = [value for value in map(figure, projects) if value is not None]
        return sum(found) if found else None

    sizes: dict[str, int] = {}
    for project in projects:
        for language, size in project.languages:
            sizes[language] = sizes.get(language, 0) + size
    stated = [project.commits_stated for project in projects]
    return Project(
        commits=joined(lambda project: project.commits) or (),
        commits_before=joined(lambda project: project.commits_before),
        # The pages are checked against the sum only when every repository states one.
        commits_stated=None if None in stated else sum(filter(None, stated)),
        created=None,
        description=organization.description,
        # The script saves a list only when something of the year is in it.
        forks=joined(lambda project: project.forks) or (),
        issues=joined(lambda project: project.issues) or (),
        issues_closed=added(lambda project: project.issues_closed),
        issues_closed_before=added(lambda project: project.issues_closed_before),
        languages=tuple(sorted(sizes.items(), key=lambda item: (-item[1], item[0]))),
        name=organization.name or organization.login,
        # The reader keeps the public ones only.
        private=False,
        pull_requests=joined(lambda project: project.pull_requests) or (),
        pull_requests_merged=added(lambda project: project.pull_requests_merged),
        pull_requests_merged_before=added(lambda project: project.pull_requests_merged_before),
        releases=joined(lambda project: project.releases),
        # Checked for each repository, in build.
        releases_full=False,
        reviews=joined(lambda project: project.reviews) or (),
        reviews_complete=all(project.reviews_complete for project in projects),
        stars=joined(lambda project: project.stars) or (),
        until=organization.until,
    )
