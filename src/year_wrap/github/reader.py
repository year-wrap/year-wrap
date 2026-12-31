"""Read a GitHub contributions file into typed figures.

The file is the answer GitHub gives to the query in the README, saved by the
user with the ``gh`` command. The tool does not call GitHub itself.
"""

import itertools
import json
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from year_wrap.errors import InputError

# Bytes of code, which run higher than any count.
MAX_BYTES = 10**12
MAX_COUNT = 10**9
MAX_FILE_BYTES = 20 * 1024 * 1024
# The languages counted for a repository: those GitHub finds most of in it.
MAX_LANGUAGES = 3
MAX_TEXT_LENGTH = 400

# The lists of contributions per repository, one for each kind.
_BY_REPOSITORY = (
    "commitContributionsByRepository",
    "issueContributionsByRepository",
    "pullRequestContributionsByRepository",
    "pullRequestReviewContributionsByRepository",
)
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_EXPECTED = (
    "unrecognized GitHub file: expected 'data.viewer.contributionsCollection', as "
    "written by the gh command in the README"
)


@dataclass(frozen=True)
class Repository:
    """A repository the member contributed to in the period."""

    # Commits, issues, pull requests and reviews together.
    contributions: int
    # The languages GitHub finds most of in it, with their bytes of code,
    # largest first. A file saved with an older command has the first only.
    languages: tuple[tuple[str, int], ...]
    name: str
    private: bool


@dataclass(frozen=True)
class Contributions:
    """Everything read from one contributions file."""

    bio: str | None
    # The total GitHub states for the calendar, to check the days against.
    calendar_total: int | None
    commits: int
    # Where the member works, as their profile says. None if the file does not.
    company: str | None
    # Every day of the period with its count of contributions, in order.
    days: tuple[tuple[date, int], ...]
    issues: int
    login: str | None
    name: str | None
    pull_requests: int
    # Merged in the period, whenever opened. None if the file does not say.
    pull_requests_merged: int | None
    # Private contributions GitHub counts in the calendar and tells no more of.
    restricted: int
    repositories: tuple[Repository, ...]
    # Whether the file lists every kind of contribution per repository.
    repositories_complete: bool
    repositories_contributed: int
    # None if the file does not say.
    repositories_created: int | None
    reviews: int


def read(path: Path) -> Contributions:
    """Read and validate the contributions file at ``path``."""
    try:
        size = os.stat(path).st_size
    except OSError:
        raise InputError("contributions file not found or not readable") from None
    if size > MAX_FILE_BYTES:
        raise InputError("contributions file is larger than the 20 MB limit")
    try:
        with open(path, "rb") as stream:
            document = json.loads(stream.read().decode("utf-8-sig"))
    except OSError:
        raise InputError("contributions file not found or not readable") from None
    except ValueError:
        # The error of the JSON parser may quote the file, so it is dropped.
        raise InputError("contributions file is not readable JSON") from None
    return parse(document)


def parse(document: object) -> Contributions:
    """Parse a decoded contributions file."""
    root = _field(document, "data") if isinstance(_field(document, "data"), dict) else document
    member = _field(root, "viewer") or _field(root, "user") or root
    collection = _field(member, "contributionsCollection")
    calendar = _field(collection, "contributionCalendar")
    weeks = _field(calendar, "weeks")
    if not isinstance(weeks, list):
        raise InputError(_EXPECTED)

    counts: dict[date, int] = {}
    for week in weeks:
        entries = _field(week, "contributionDays")
        if not isinstance(entries, list):
            raise InputError(_EXPECTED)
        for entry in entries:
            day = _day(_field(entry, "date"))
            if day in counts:
                raise InputError("contributionCalendar: a day appears more than once")
            counts[day] = _count(_field(entry, "contributionCount"), "contributionCount")
    if not counts:
        raise InputError("contributionCalendar: the file has no days")
    days = tuple(sorted(counts.items()))
    for (earlier, _), (later, _) in itertools.pairwise(days):
        if later - earlier != timedelta(days=1):
            raise InputError("contributionCalendar: the days are not consecutive")

    created = _field(collection, "totalRepositoryContributions")
    merged = _field(_field(root, "pullRequestsMerged"), "issueCount")
    repositories = _repositories(collection)
    stated = _field(calendar, "totalContributions")
    return Contributions(
        bio=_text(_field(member, "bio")),
        calendar_total=_count(stated, "totalContributions") if stated is not None else None,
        commits=_total(collection, "totalCommitContributions"),
        company=_text(_field(member, "company")),
        days=days,
        issues=_total(collection, "totalIssueContributions"),
        login=_text(_field(member, "login")),
        name=_text(_field(member, "name")),
        pull_requests=_total(collection, "totalPullRequestContributions"),
        pull_requests_merged=_count(merged, "pullRequestsMerged") if merged is not None else None,
        restricted=_total(collection, "restrictedContributionsCount"),
        repositories=repositories,
        repositories_complete=all(
            isinstance(_field(collection, listing), list) for listing in _BY_REPOSITORY
        ),
        # GitHub states how many were committed to; the lists add those with
        # only issues, pull requests or reviews.
        repositories_contributed=max(
            _total(collection, "totalRepositoriesWithContributedCommits"), len(repositories)
        ),
        repositories_created=(
            _count(created, "totalRepositoryContributions") if created is not None else None
        ),
        reviews=_total(collection, "totalPullRequestReviewContributions"),
    )


def _repositories(collection: object) -> tuple[Repository, ...]:
    """Add up the contributions of every kind for each repository."""
    counts: dict[str, int] = {}
    languages: dict[str, tuple[tuple[str, int], ...]] = {}
    private: set[str] = set()
    for listing in _BY_REPOSITORY:
        listed = _field(collection, listing)
        for entry in listed if isinstance(listed, list) else []:
            repository = _field(entry, "repository")
            name = _field(repository, "nameWithOwner")
            if not isinstance(name, str) or not name.strip() or len(name) > MAX_TEXT_LENGTH:
                raise InputError(f"{listing}: unreadable repository name")
            name = name.strip()
            count = _count(_field(_field(entry, "contributions"), "totalCount"), "totalCount")
            counts[name] = counts.get(name, 0) + count
            found = _languages(repository)
            if found:
                languages[name] = found
            # A repository not marked as public in every list is private.
            if _field(repository, "isPrivate") is not False:
                private.add(name)
    return tuple(
        Repository(
            contributions=count,
            languages=languages.get(name, ()),
            name=name,
            private=name in private,
        )
        for name, count in counts.items()
    )


def _languages(repository: object) -> tuple[tuple[str, int], ...]:
    """The first languages of a repository by bytes of code, largest first."""
    edges = _field(_field(repository, "languages"), "edges")
    if not isinstance(edges, list):
        # An older command asked for the main language alone.
        primary = _text(_field(_field(repository, "primaryLanguage"), "name"))
        return ((primary, 1),) if primary else ()
    sizes: dict[str, int] = {}
    for edge in edges:
        language = _text(_field(_field(edge, "node"), "name"))
        size = _field(edge, "size")
        if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= MAX_BYTES:
            raise InputError("size: unreadable value")
        if language and size:
            sizes[language] = size
    ordered = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    return tuple(ordered[:MAX_LANGUAGES])


def _field(parent: object, name: str) -> object:
    return parent.get(name) if isinstance(parent, dict) else None


def _count(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_COUNT:
        raise InputError(f"{name}: unreadable value")
    return value


def _total(collection: object, name: str) -> int:
    """A total that is absent counts as zero: an older query may not ask for it."""
    value = _field(collection, name)
    return 0 if value is None else _count(value, name)


def _day(value: object) -> date:
    if isinstance(value, str) and _DAY.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise InputError("contributionCalendar: unreadable date")


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text if text and text.isprintable() and len(text) <= MAX_TEXT_LENGTH else None
