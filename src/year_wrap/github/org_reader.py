"""Read a GitHub organization file into typed figures.

The file holds the answers GitHub gives to the script of ``github-script``,
saved by the user with the ``gh`` command: what the organization says of
itself, then the answers of a repository file for each of its repositories,
one after another. The tool does not call GitHub itself.
"""

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from year_wrap.errors import InputError
from year_wrap.github import repo_reader
from year_wrap.github.reader import _field, _text
from year_wrap.github.repo_reader import Project

# An organization file holds a repository file for each repository.
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_REPOSITORIES = 10_000

_EXPECTED = (
    "unrecognized GitHub file: expected 'data.organization' and then the answers "
    "about its repositories, as written by the script of 'year-wrap github-script'"
)


@dataclass(frozen=True)
class Organization:
    """Everything read from one organization file."""

    description: str | None
    login: str
    # The name its page shows, when it has one.
    name: str | None
    # Each public repository of the file, in the order of the file.
    repositories: tuple[Project, ...]
    # The day the lists of stars and forks reach back to, when the file says:
    # one saved before it did stops at the start of the year.
    since: date | None
    # The last day that was asked for, when the file says.
    until: date | None


def read(path: Path) -> Organization:
    """Read and validate the organization file at ``path``."""
    try:
        size = os.stat(path).st_size
    except OSError:
        raise InputError("organization file not found or not readable") from None
    if size > MAX_FILE_BYTES:
        raise InputError("organization file is larger than the 200 MB limit")
    try:
        with open(path, "rb") as stream:
            text = stream.read().decode("utf-8-sig")
    except OSError:
        raise InputError("organization file not found or not readable") from None
    except ValueError:
        raise InputError("organization file is not readable JSON") from None
    return parse(repo_reader._documents(text, "organization"))


def parse(documents: list[object]) -> Organization:
    """Parse the decoded answers of an organization file."""
    description: str | None = None
    login: str | None = None
    name: str | None = None
    since: date | None = None
    until: date | None = None
    # The answers about each repository, by its name.
    answers: dict[str, list[object]] = {}

    for document in documents:
        root = _field(document, "data") if isinstance(_field(document, "data"), dict) else document
        fetched = _field(root, "fetched")
        if isinstance(fetched, dict):
            since = repo_reader._moment(_field(fetched, "since"), "since")
            if _field(fetched, "until") is not None:
                until = repo_reader._moment(_field(fetched, "until"), "until")
            continue
        described = _field(root, "organization")
        if isinstance(described, dict):
            stated = _text(_field(described, "login"))
            if stated is None or (login is not None and stated != login):
                raise InputError(_EXPECTED)
            login = stated
            description = _text(_field(described, "description")) or description
            name = _text(_field(described, "name")) or name
            continue
        # The year before comes under a name of its own.
        repository = _field(root, "repository") or _field(root, "previous")
        owned = _text(_field(repository, "nameWithOwner"))
        if owned is None:
            raise InputError(_EXPECTED)
        answers.setdefault(owned, []).append(document)
        if len(answers) > MAX_REPOSITORIES:
            raise InputError("organization file has too many repositories")

    if login is None or not answers:
        raise InputError(_EXPECTED)
    # Only what anyone can see goes on the card. A repository that is not
    # public is left out whole, whatever the account that saved the file can see.
    repositories = tuple(
        project
        for project in (repo_reader.parse(found, within=True) for found in answers.values())
        if not project.private
    )
    if not repositories:
        raise InputError("organization file: no public repository in it")
    if not any(project.commits for project in repositories):
        raise InputError("organization file: no commits in the period")
    return Organization(
        description=description,
        login=login,
        name=name,
        repositories=repositories,
        since=since,
        until=until,
    )
