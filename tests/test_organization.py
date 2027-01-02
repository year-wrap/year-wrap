"""The GitHub organization source: reading an organization file and laying it out."""

import dataclasses
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import make_photo
from make_fixtures import FIXTURES, organization_documents
from test_render import MAX_GIF_BYTES, assert_edges_clear

from year_wrap import cli
from year_wrap.errors import InputError
from year_wrap.github import org_present, org_reader, repo_present, repo_reader
from year_wrap.github.org_present import Options
from year_wrap.render import PAGES, Card

ORGANIZATION = FIXTURES / "organization.json"
SCRIPT = Path(__file__).parent.parent / "src" / "year_wrap" / "github" / "github-data.sh"

type Save = Callable[[list[dict[str, Any]]], Path]


@pytest.fixture
def save(tmp_path: Path) -> Save:
    def _save(documents: list[dict[str, Any]]) -> Path:
        path = tmp_path / "input" / "organization.json"
        path.parent.mkdir(exist_ok=True)
        # One answer after another, as the script writes them.
        path.write_text("\n".join(json.dumps(document) for document in documents), encoding="utf-8")
        return path

    return _save


def documents(**changes: Any) -> list[dict[str, Any]]:
    return [dict(document) for document in organization_documents(**changes)]


def described(document: dict[str, Any]) -> dict[str, Any]:
    """What an answer says of its repository."""
    data = document["data"]
    found: dict[str, Any] = data["repository"] if "repository" in data else data["previous"]
    return found


def of(pages: list[dict[str, Any]], index: int) -> list[dict[str, Any]]:
    """The answers about one repository."""
    name = f"example-org/sample-repository-{index}"
    return [page for page in pages[2:] if described(page)["nameWithOwner"] == name]


def test_fixture_is_read() -> None:
    organization = org_reader.read(ORGANIZATION)
    assert organization.login == "example-org"
    assert organization.name == "Example Organization"
    assert organization.description
    names = [project.name for project in organization.repositories]
    # The second is private, and is not read.
    assert names == [f"example-org/sample-repository-{index}" for index in (0, 2, 3)]
    assert not any(project.private for project in organization.repositories)
    for project in organization.repositories:
        assert project.commits and project.commits_before
        assert project.stars and project.forks and project.releases


def test_answers_one_after_another_read_like_one_list(save: Save) -> None:
    assert org_reader.read(save(documents())) == org_reader.read(ORGANIZATION)


def test_each_repository_reads_as_its_own_file_does() -> None:
    pages = documents(private=None)
    organization = org_reader.parse(list(pages))
    for index, project in enumerate(organization.repositories):
        assert project == repo_reader.parse(list(of(pages, index)))


def test_figures_are_those_of_the_repositories_added_up() -> None:
    organization = org_reader.read(ORGANIZATION)
    review = org_present.build(organization, Options())
    assert review.name == "Example Organization"
    assert review.description == organization.description
    assert review.title == "GitHub 2026 Year In Review"
    assert review.period[0] == date(2026, 1, 1)
    singles = [
        repo_present.build(project, repo_present.Options()).summary
        for project in organization.repositories
    ]
    summary: Any = review.summary
    totals = summary["totals"]
    for figure in (
        "commits",
        "contributions",
        "issues_closed",
        "issues_closed_previous",
        "lines_added",
        "new_forks",
        "new_stars",
        "pull_requests_merged",
        "pull_requests_merged_previous",
        "releases",
    ):
        assert totals[figure] == sum(single["totals"][figure] for single in singles), figure  # type: ignore[index]
    assert review.counter is not None and review.counter.value == totals["contributions"]
    assert [tile.label.split(" \N{MIDDLE DOT}")[0] for tile in review.totals] == [
        "repositories",
        "contributors",
        "active days",
        "best day",
        "commits",
        "lines added",
    ]
    assert review.totals[0].value == totals["repositories"] == 3
    # The same twelve people work in every repository, and count once.
    assert review.totals[1].value == totals["contributors"] == 12
    assert totals["contributors_previous"] == 9
    assert [tile.label for tile in review.tiles] == [
        "PRs merged",
        "issues closed",
        "releases",
        "new stars",
        "new forks",
    ]
    # New forks add up in a curve of their own, and have no bars.
    assert review.charts == ()
    assert [curve.label for curve in review.curves] == [
        "NEW STARS",
        "NEW FORKS",
        "NEW REPOSITORIES",
        "CONTRIBUTORS",
    ]
    # Two of the three public repositories were made in the year.
    assert [curve.totals[-1] for curve in review.curves] == [
        totals["new_stars"],
        totals["new_forks"],
        totals["new_repositories"],
        totals["contributors"],
    ]
    assert totals["new_repositories"] == 2
    assert not {"monthly-forks", "weekday-forks"} & set(summary["blocks"])
    assert review.shares is not None and review.shares.rows[0][0] == "Python"
    assert summary["source"] == "github-organization"
    assert "top_contributors" not in summary
    assert list(summary) == sorted(summary)
    assert review.warnings == ()


def test_repositories_are_ranked_and_a_private_one_is_left_out_whole() -> None:
    organization = org_reader.read(ORGANIZATION)
    review = org_present.build(organization, Options())
    assert review.ranking is not None and review.ranking.title == "TOP REPOSITORIES"
    # Drawn above the languages.
    assert review.ranking_first
    # Without the owner, which is the name on the card.
    assert [row.lead for row in review.ranking.rows] == [
        "sample-repository-0",
        "sample-repository-2",
        "sample-repository-3",
    ]
    counts = [row.figures[0][0] for row in review.ranking.rows]
    assert counts == sorted(counts, reverse=True)
    summary: Any = review.summary
    assert [entry["name"] for entry in summary["top_repositories"]] == [
        f"example-org/sample-repository-{index}" for index in (0, 2, 3)
    ]
    assert "sample-repository-1" not in repr(review)
    # No person is named either.
    assert "sample-person" not in repr(review)

    # None of its figures count: the card is that of the public three alone.
    public = [page for page in documents() if page not in of(documents(), 1)]
    assert org_present.build(org_reader.parse(list(public)), Options()) == review
    # A repository is public only when the file says so.
    unstated = documents()
    for page in unstated[2:]:
        described(page).pop("isPrivate", None)
    with pytest.raises(InputError) as caught:
        org_reader.parse(list(unstated))
    assert "no public repository" in str(caught.value)


def test_figures_are_compared_with_the_year_before() -> None:
    organization = org_reader.read(ORGANIZATION)
    assert organization.since == date(2025, 1, 1)
    review = org_present.build(organization, Options())
    summary: Any = review.summary
    totals = summary["totals"]
    compared = {
        tile.label: tile.previous
        for tile in (*review.tiles, *review.totals)
        if tile.previous is not None
    }
    assert compared == {
        "PRs merged": totals["pull_requests_merged_previous"],
        "commits": totals["commits_previous"],
        "contributors": totals["contributors_previous"],
        "issues closed": totals["issues_closed_previous"],
        "new forks": totals["new_forks_previous"],
        "new stars": totals["new_stars_previous"],
        "releases": totals["releases_previous"],
    }
    assert all(compared.values())
    # The days of the year before only: the lists reach further back than that.
    stars = [day for project in organization.repositories for day in project.stars or ()]
    assert totals["new_stars_previous"] == sum(day.year == 2025 for day in stars)
    assert totals["new_stars_previous"] + totals["new_stars"] < len(stars)
    assert totals["new_repositories_previous"] == 0

    # A file that does not say how far back it reaches stops at the start of
    # the year, with a few stars of the year before on its last page.
    short = org_present.build(dataclasses.replace(organization, since=None), Options())
    labels = {tile.label for tile in (*short.tiles, *short.totals) if tile.previous is not None}
    assert labels == {"PRs merged", "commits", "contributors", "issues closed", "releases"}
    assert short.summary["totals"]["new_stars_previous"] is None  # type: ignore[index]


def test_languages_are_those_of_the_work_of_the_period() -> None:
    organization = org_reader.read(ORGANIZATION)
    busy, *others = organization.repositories
    # A repository of much code in another language, which nobody touched.
    still = dataclasses.replace(
        others[0],
        commits=(),
        issues=(),
        languages=(("C", 10**11),),
        name="example-org/still",
        pull_requests=(),
        reviews=(),
    )
    # One in a language of its own, with a third of the contributions of the rest.
    worked = dataclasses.replace(busy, languages=(("Elixir", 5),), name="example-org/worked")
    review = org_present.build(
        dataclasses.replace(organization, repositories=(*others, still, worked)), Options()
    )
    assert review.shares is not None
    shares = dict(review.shares.rows)
    assert "C" not in shares
    assert review.shares.rows[0][0] == "Elixir"
    summary: Any = review.summary
    assert summary["languages"][0]["name"] == "Elixir"
    assert sum(entry["share_percent"] for entry in summary["languages"]) <= 100.1


def test_only_the_most_active_repositories_are_listed() -> None:
    review = org_present.build(
        org_reader.parse(list(documents(private=None, repositories=8))), Options()
    )
    assert review.ranking is not None
    assert len(review.ranking.rows) == org_present.MAX_REPOSITORIES
    assert review.totals[0].value == 8
    for page in PAGES:
        assert_edges_clear(Card(review, page).frame())


def test_a_repository_without_commits_or_a_branch_is_read() -> None:
    pages = documents(days=60, private=None, repositories=3)
    for page in of(pages, 1):
        history = (described(page).get("defaultBranchRef") or {}).get("target", {}).get("history")
        if history and "repository" in page["data"]:
            history.update(nodes=[], totalCount=0)
    # An empty repository has no default branch.
    for page in of(pages, 2):
        if "defaultBranchRef" in described(page):
            described(page)["defaultBranchRef"] = None
        for listing in ("issues", "pullRequests"):
            if listing in described(page):
                described(page)[listing]["nodes"] = []
    # A list with nothing of the year in it is not saved at all.
    pages = [
        page
        for page in pages
        if page not in of(pages, 2) or not {"issues", "stargazers"} & set(described(page))
    ]
    organization = org_reader.parse(list(pages))
    quiet, empty = organization.repositories[1:]
    assert empty.issues == () and empty.stars is None
    assert not quiet.commits and not empty.commits
    review = org_present.build(organization, Options())
    # The quiet one still has pull requests and issues of people; the empty one has nothing.
    assert review.totals[0].label == "repositories"
    assert review.totals[0].value == 2
    assert review.ranking is not None
    assert [row.lead for row in review.ranking.rows] == [
        "sample-repository-0",
        "sample-repository-1",
    ]


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda pages: pages.pop(0), "unrecognized GitHub file"),
        (lambda pages: pages[0]["data"]["organization"].pop("login"), "unrecognized GitHub file"),
        (lambda pages: pages.__delitem__(slice(1, None)), "unrecognized GitHub file"),
        (lambda pages: described(pages[3]).pop("nameWithOwner"), "unrecognized GitHub file"),
        (lambda pages: pages.append({"data": {"viewer": {}}}), "unrecognized GitHub file"),
        (
            lambda pages: [
                described(page)["defaultBranchRef"]["target"]["history"].update(nodes=[])
                for page in pages[2:]
                if "repository" in page["data"] and "defaultBranchRef" in described(page)
            ],
            "no commits",
        ),
        (
            lambda pages: described(pages[2])["defaultBranchRef"]["target"]["history"]["nodes"][
                0
            ].update(committedDate="SENTINEL-DATA"),
            "committedDate: unreadable date",
        ),
    ],
)
def test_damaged_files_are_refused_without_quoting_them(
    save: Save, damage: Callable[[list[dict[str, Any]]], object], message: str
) -> None:
    pages = documents(days=60, private=None, repositories=2)
    damage(pages)
    with pytest.raises(InputError) as caught:
        org_reader.read(save(pages))
    assert message in str(caught.value)
    assert "SENTINEL" not in str(caught.value)


def test_not_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "organization.json"
    path.write_text('{"data": SENTINEL-DATA', encoding="utf-8")
    with pytest.raises(InputError) as caught:
        org_reader.read(path)
    assert str(caught.value) == "organization file is not readable JSON"


def test_long_release_lists_warn() -> None:
    pages = documents(days=60, private=None, repositories=2)
    listed = described(of(pages, 1)[0])["releases"]["nodes"]
    listed[:] = [{"isDraft": False, "publishedAt": "2026-02-01T00:00:00Z"}] * 100
    review = org_present.build(org_reader.parse(list(pages)), Options())
    assert any("100 releases" in warning for warning in review.warnings)
    # A full list that reaches back before the period is complete.
    listed[-1] = {"isDraft": False, "publishedAt": "2025-06-01T00:00:00Z"}
    review = org_present.build(org_reader.parse(list(pages)), Options())
    assert review.warnings == ()


def test_a_full_file_draws_every_block_and_nothing_overflows() -> None:
    full = org_present.build(org_reader.read(ORGANIZATION), Options(photo=True))
    assert sorted(full.summary["blocks"]) == sorted(org_present.BLOCKS)  # type: ignore[call-overload]
    assert list(org_present.BLOCKS) == sorted(org_present.BLOCKS)
    for page in PAGES:
        assert_edges_clear(Card(full, page, make_photo()).frame())


def test_large_figures_fit() -> None:
    review = org_present.build(org_reader.parse(list(documents(scale=97_531))), Options())
    for page in PAGES:
        assert_edges_clear(Card(review, page).frame())


def test_script_saves_what_the_reader_takes() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    assert "organization(login: $login) {\n    login\n    name\n    description\n" in script
    # A run that was stopped goes on, and one that meets the limit waits.
    assert '[ -f "${kept}/${name}.json" ] && continue' in script
    assert "gh api rate_limit" in script
    # Only public repositories are asked about, whatever the account can see.
    assert "isFork: false, privacy: PUBLIC," in script
    assert "is not a public repository" in script
    # Some repositories alone can be read, by their names after the year.
    assert "organization NAME [YEAR [REPOSITORY...]]" in script
    # Every answer about a repository names it: that is how they are told apart.
    for function in ("commits", "pull_requests", "issues", "stars", "forks", "commits_before"):
        body = script.split(f"\n{function}() {{\n")[1].split("\n}\n")[0]
        assert "nameWithOwner" in body, function
    readme = (SCRIPT.parents[3] / "README.md").read_text(encoding="utf-8")
    assert "year-wrap github-script | sh -s -- organization NAME 2026" in readme
    assert "year-wrap github-organization github-organization-NAME-2026.json" in readme


def test_cli_writes_the_card(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    arguments = ["github-organization", str(ORGANIZATION), str(out), "--summary"]
    assert cli.main(arguments) == cli.EXIT_OK
    stem = "github-example-organization-2026-dark"
    data = (out / f"{stem}.gif").read_bytes()
    assert data[:6] == b"GIF89a"
    assert len(data) <= MAX_GIF_BYTES
    summary = json.loads((out / f"{stem}.json").read_text(encoding="utf-8"))
    assert summary["source"] == "github-organization"
    assert summary["totals"]["repositories"] == 3
    printed = capsys.readouterr()
    assert "read: organization file recognized" in printed.out
    # The names in the file are printed only as part of the name of the files.
    shown = (printed.out + printed.err).replace(str(tmp_path), "").replace(stem, "")
    assert "sample" not in shown and "example" not in shown.casefold()


def test_no_description_leaves_the_line_out(tmp_path: Path) -> None:
    organization = org_reader.read(ORGANIZATION)
    review = org_present.build(organization, Options(description=""))
    assert review.description is None
    assert "description" not in review.summary["blocks"]  # type: ignore[operator]
    out = tmp_path / "out"
    arguments = ["github-organization", str(ORGANIZATION), str(out), "--summary"]
    assert cli.main([*arguments, "--no-description"]) == cli.EXIT_OK
    summary = json.loads(
        (out / "github-example-organization-2026-dark.json").read_text(encoding="utf-8")
    )
    assert "description" not in summary["blocks"]
    assert cli.main([*arguments, "--no-description", "--description", "A line"]) == cli.EXIT_USAGE


def test_script_keeps_what_it_fetched_until_the_file_is_written() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    written = script.index('mv "$partial" "$file"')
    # What a stopped run goes on from is dropped only after that.
    assert script.count('rm -rf "$kept"') == 1
    assert script.index('rm -rf "$kept"') > written
    # A picture that cannot be asked for does not stop the run.
    asked = [line for line in script.splitlines() if line.lstrip().startswith("photo=$(")]
    assert len(asked) == 3
    assert all(line.endswith("|| photo=") for line in asked)


def test_period_reaches_the_last_day_that_was_asked_for() -> None:
    organization = org_reader.parse(list(documents(days=200, private=None, repositories=2)))
    assert organization.until == date(2026, 12, 31)
    review = org_present.build(organization, Options())
    assert review.period[1] == date(2026, 12, 31)
    older = org_present.build(dataclasses.replace(organization, until=None), Options())
    assert older.period[1] < date(2026, 8, 1)
