"""Read a GitHub repository file into typed figures.

The file holds the answers GitHub gives to the queries in the README, saved by
the user with the ``gh`` command: one answer after another, as ``gh`` writes
the pages of a long list. The tool does not call GitHub itself.
"""

import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from year_wrap.errors import InputError
from year_wrap.github.reader import MAX_TEXT_LENGTH, _count, _field, _text

MAX_BYTES = 10**15
# Every pull request, star and fork of a repository is in its file.
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_PAGES = 100_000
# GitHub lists at most this many releases in one answer.
RELEASES_PER_ANSWER = 100

# How GitHub marks the account of an app: by its kind, or in its name.
_APP_KIND = "Bot"
_APP_NAME = "[bot]"

_NO_ACTIVITY = (
    "repository file: no pull requests or issues in it; save it again with the commands "
    "in the README"
)

# The searches of the first query, by the names the README gives them.
_SEARCHES = ("issuesClosed", "issuesClosedBefore", "pullRequestsMerged", "pullRequestsMergedBefore")

_EXPECTED = (
    "unrecognized GitHub file: expected 'data.repository' with the history of its "
    "default branch, as written by the gh command in the README"
)


@dataclass(frozen=True)
class Commit:
    """One commit on the default branch."""

    additions: int
    day: date
    deletions: int
    # The account of the author, when GitHub knows one.
    login: str | None


@dataclass(frozen=True)
class Project:
    """Everything read from one repository file."""

    commits: tuple[Commit, ...]
    # How many commits GitHub states for the period, to check the pages against.
    commits_stated: int | None
    # The commits of the year before, for its contributors, or None when the
    # file has none. Only their days and authors are read.
    commits_before: tuple[Commit, ...] | None
    # The day the repository was made, or None when the file does not say.
    created: date | None
    description: str | None
    # The day each fork was made, or None when the file has no forks.
    forks: tuple[date, ...] | None
    # The day each issue was opened by a person, in any year.
    issues: tuple[date, ...]
    issues_closed: int | None
    # The same count for the year before, if the file has it.
    issues_closed_before: int | None
    # Each language with its bytes of code, largest first.
    languages: tuple[tuple[str, int], ...]
    name: str
    private: bool
    # The day each pull request was opened by a person, in any year.
    pull_requests: tuple[date, ...]
    pull_requests_merged: int | None
    pull_requests_merged_before: int | None
    # The day each release was published, or None when the file lists none.
    releases: tuple[date, ...] | None
    # Whether GitHub gave as many releases as one answer holds, latest first:
    # older ones may then be missing.
    releases_full: bool
    # The day each review was submitted by a person other than the author of
    # the pull request, whose replies GitHub records as reviews too.
    reviews: tuple[date, ...]
    # Whether the file has every review of every pull request.
    reviews_complete: bool
    # The day of each star, or None when the file has no stars.
    stars: tuple[date, ...] | None
    # The last day that was asked for, when the file says: one saved before it
    # did ends on the day of the last thing that happened.
    until: date | None


def read(path: Path) -> Project:
    """Read and validate the repository file at ``path``."""
    try:
        size = os.stat(path).st_size
    except OSError:
        raise InputError("repository file not found or not readable") from None
    if size > MAX_FILE_BYTES:
        raise InputError("repository file is larger than the 200 MB limit")
    try:
        with open(path, "rb") as stream:
            text = stream.read().decode("utf-8-sig")
    except OSError:
        raise InputError("repository file not found or not readable") from None
    except ValueError:
        raise InputError("repository file is not readable JSON") from None
    return parse(_documents(text))


def _documents(text: str, kind: str = "repository") -> list[object]:
    """Split a file of JSON documents written one after another."""
    decoder = json.JSONDecoder()
    documents: list[object] = []
    position = 0
    try:
        while True:
            while position < len(text) and text[position].isspace():
                position += 1
            if position >= len(text):
                break
            document, position = decoder.raw_decode(text, position)
            # With --slurp the pages come as one list.
            documents.extend(document if isinstance(document, list) else [document])
            if len(documents) > MAX_PAGES:
                raise InputError(f"{kind} file has too many answers")
    except ValueError:
        # The error of the JSON parser may quote the file, so it is dropped.
        raise InputError(f"{kind} file is not readable JSON") from None
    return documents


def parse(documents: list[object], *, within: bool = False) -> Project:
    """Parse the decoded answers of a repository file.

    ``within`` is for one repository among those of an organization, which may
    have no commits in the period, or no default branch at all, and whose
    lists are saved only when something of the year is in them.
    """
    commits: list[Commit] = []
    commits_before: list[Commit] | None = None
    commits_stated: int | None = None
    counts: dict[str, int] = {}
    created: date | None = None
    description: str | None = None
    forks: list[date] | None = None
    issues: list[date] | None = None
    languages: tuple[tuple[str, int], ...] = ()
    name: str | None = None
    private = True
    pull_requests: list[date] | None = None
    releases: tuple[date, ...] | None = None
    releases_full = False
    reviews: list[date] = []
    reviews_complete = True
    stars: list[date] | None = None
    until: date | None = None
    seen_history = False

    for document in documents:
        root = _field(document, "data") if isinstance(_field(document, "data"), dict) else document
        # The year before comes under a name of its own.
        earlier = _field(
            _field(_field(_field(root, "previous"), "defaultBranchRef"), "target"), "history"
        )
        nodes_before = _field(earlier, "nodes")
        if isinstance(nodes_before, list):
            commits_before = commits_before if commits_before is not None else []
            commits_before.extend(_commit(node) for node in nodes_before)

        fetched = _field(root, "fetched")
        if isinstance(fetched, dict):
            if _field(fetched, "until") is not None:
                until = _moment(_field(fetched, "until"), "until")
            continue

        repository = _field(root, "repository")
        if not isinstance(repository, dict):
            # An empty repository has no history in the year before either.
            if isinstance(_field(root, "previous"), dict):
                continue
            raise InputError(_EXPECTED)

        stated = _text(_field(repository, "nameWithOwner"))
        if stated:
            if name is not None and stated != name:
                raise InputError("repository file: the answers are about different repositories")
            name = stated
            description = _text(_field(repository, "description")) or description
            if _field(repository, "createdAt") is not None:
                created = _moment(_field(repository, "createdAt"), "createdAt")
            # Public once one answer says so: not every answer says either.
            private = private and _field(repository, "isPrivate") is not False

        history = _field(_field(_field(repository, "defaultBranchRef"), "target"), "history")
        nodes = _field(history, "nodes")
        if isinstance(nodes, list):
            seen_history = True
            total = _field(history, "totalCount")
            if total is not None:
                commits_stated = _count(total, "totalCount")
            commits.extend(_commit(node) for node in nodes)

        edges = _field(_field(repository, "languages"), "edges")
        if isinstance(edges, list) and not languages:
            languages = tuple(_language(edge) for edge in edges)

        listed = _field(_field(repository, "releases"), "nodes")
        if isinstance(listed, list) and releases is None:
            releases = tuple(
                _moment(_field(release, "publishedAt"), "publishedAt")
                for release in listed
                if _field(release, "isDraft") is not True
                and _field(release, "publishedAt") is not None
            )
            releases_full = len(listed) >= RELEASES_PER_ANSWER

        opened = _field(_field(repository, "issues"), "nodes")
        if isinstance(opened, list):
            issues = issues if issues is not None else []
            issues.extend(
                _moment(_field(node, "createdAt"), "createdAt")
                for node in opened
                if not _app(_field(node, "author"))
            )

        pulls = _field(_field(repository, "pullRequests"), "nodes")
        if isinstance(pulls, list):
            pull_requests = pull_requests if pull_requests is not None else []
            for node in pulls:
                author = _field(node, "author")
                if not _app(author):
                    pull_requests.append(_moment(_field(node, "createdAt"), "createdAt"))
                found, complete = _reviews(_field(node, "reviews"), author)
                reviews.extend(found)
                reviews_complete = reviews_complete and complete

        forked = _field(_field(repository, "forks"), "nodes")
        if isinstance(forked, list):
            forks = forks if forks is not None else []
            forks.extend(_moment(_field(node, "createdAt"), "createdAt") for node in forked)

        starred = _field(_field(repository, "stargazers"), "edges")
        if isinstance(starred, list):
            stars = stars if stars is not None else []
            stars.extend(_moment(_field(edge, "starredAt"), "starredAt") for edge in starred)

        for key in _SEARCHES:
            value = _field(_field(root, key), "issueCount")
            if value is not None:
                counts[key] = _count(value, key)

    if name is None or not (seen_history or within):
        raise InputError(_EXPECTED)
    if not (commits or within):
        raise InputError("repository file: no commits in the period")
    if (issues is None or pull_requests is None) and not within:
        raise InputError(_NO_ACTIVITY)
    return Project(
        commits=tuple(commits),
        commits_before=tuple(commits_before) if commits_before is not None else None,
        commits_stated=commits_stated,
        created=created,
        description=description,
        forks=tuple(forks) if forks is not None else None,
        issues=tuple(issues or ()),
        issues_closed=counts.get("issuesClosed"),
        issues_closed_before=counts.get("issuesClosedBefore"),
        languages=languages,
        name=name,
        private=private,
        pull_requests=tuple(pull_requests or ()),
        pull_requests_merged=counts.get("pullRequestsMerged"),
        pull_requests_merged_before=counts.get("pullRequestsMergedBefore"),
        releases=releases,
        releases_full=releases_full,
        reviews=tuple(reviews),
        reviews_complete=reviews_complete,
        stars=tuple(stars) if stars is not None else None,
        until=until,
    )


def _commit(node: object) -> Commit:
    login = _field(_field(_field(node, "author"), "user"), "login")
    additions, deletions = _field(node, "additions"), _field(node, "deletions")
    return Commit(
        additions=0 if additions is None else _count(additions, "additions"),
        day=_moment(_field(node, "committedDate"), "committedDate"),
        deletions=0 if deletions is None else _count(deletions, "deletions"),
        login=_text(login),
    )


def _app(author: object) -> bool:
    """Whether an author is an app. An account that is gone counts as a person."""
    login = _field(author, "login")
    return _field(author, "__typename") == _APP_KIND or (
        isinstance(login, str) and login.endswith(_APP_NAME)
    )


def _reviews(listed: object, author: object) -> tuple[list[date], bool]:
    """The days of the reviews of one pull request, and whether all are listed."""
    nodes = _field(listed, "nodes")
    if not isinstance(nodes, list):
        return [], True
    days = []
    for node in nodes:
        reviewer = _field(node, "author")
        own = _field(author, "login")
        # A review still being written has no day.
        if (
            _field(node, "submittedAt") is None
            or _app(reviewer)
            or (isinstance(own, str) and _field(reviewer, "login") == own)
        ):
            continue
        days.append(_moment(_field(node, "submittedAt"), "submittedAt"))
    stated = _field(listed, "totalCount")
    return days, stated is None or _count(stated, "totalCount") <= len(nodes)


def _language(edge: object) -> tuple[str, int]:
    name = _text(_field(_field(edge, "node"), "name"))
    if name is None:
        raise InputError("languages: unreadable name")
    # Bytes of code, which run higher than any count.
    size = _field(edge, "size")
    if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= MAX_BYTES:
        raise InputError("size: unreadable value")
    return name, size


def _moment(value: object, name: str) -> date:
    """The day of a moment in time, in UTC."""
    if isinstance(value, str) and len(value) <= MAX_TEXT_LENGTH:
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            pass
        else:
            return (moment.astimezone(UTC) if moment.tzinfo else moment).date()
    raise InputError(f"{name}: unreadable date")
