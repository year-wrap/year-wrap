"""The GitHub repository source: reading a repository file and laying it out."""

import dataclasses
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import make_photo
from make_fixtures import FIXTURES, repository_documents
from test_render import MAX_GIF_BYTES, assert_edges_clear

from year_wrap import cli, encode
from year_wrap.errors import InputError
from year_wrap.github import reader, repo_present, repo_reader
from year_wrap.github.repo_present import Options
from year_wrap.render import PAGES, Card, change

REPOSITORY = FIXTURES / "repository.json"

type Save = Callable[[list[dict[str, Any]]], Path]


@pytest.fixture
def save(tmp_path: Path) -> Save:
    def _save(documents: list[dict[str, Any]]) -> Path:
        path = tmp_path / "input" / "repository.json"
        path.parent.mkdir(exist_ok=True)
        # One answer after another, as gh writes the pages without --slurp.
        path.write_text("".join(json.dumps(document) for document in documents), encoding="utf-8")
        return path

    return _save


def documents(**changes: Any) -> list[dict[str, Any]]:
    return [dict(document) for document in repository_documents(**changes)]


def history(document: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = document["data"]["repository"]["defaultBranchRef"]["target"]["history"]
    return found


def run(*arguments: object) -> int:
    return cli.main([str(argument) for argument in arguments])


def test_fixture_is_read() -> None:
    project = repo_reader.read(REPOSITORY)
    assert project.name == "example-org/sample-repository"
    assert not project.private
    assert project.commits_stated == len(project.commits) > 500
    assert project.issues_closed == 310
    assert project.pull_requests_merged == 540
    assert project.stars is not None and len(project.stars) == 90
    assert project.forks is not None and len(project.forks) == 40
    # A draft is not a release.
    assert project.releases is not None and len(project.releases) == 19
    assert project.languages[0][0] == "Python"
    # Those of people only: an app opened some, and gave some reviews.
    assert 0 < len(project.pull_requests) < 60
    assert 0 < len(project.issues) < 45
    assert project.reviews and project.reviews_complete


def test_pages_one_after_another_read_like_one_list(save: Save) -> None:
    assert repo_reader.read(save(documents())) == repo_reader.read(REPOSITORY)


def test_period_is_the_year_of_the_commits(save: Save) -> None:
    review = repo_present.build(repo_reader.read(REPOSITORY), Options())
    assert review.period[0] == date(2026, 1, 1)
    assert review.period[1].year == 2026
    assert review.title == "GitHub 2026 Year In Review"
    assert review.counter is not None and review.curve is not None
    assert review.curve.totals[-1] == review.counter.value
    # Commits of two years: the period starts on the day of the first.
    review = repo_present.build(
        repo_reader.read(save(documents(days=120, start=date(2025, 11, 1)))), Options()
    )
    assert date(2025, 11, 1) <= review.period[0] <= date(2025, 11, 5)


def test_figures_add_up() -> None:
    project = repo_reader.read(REPOSITORY)
    review = repo_present.build(project, Options())
    assert review.counter is not None and review.counter.label == "contributions"
    total = review.counter.value
    summary: Any = review.summary
    kinds = summary["totals"]["contributions_by_kind"]
    assert list(kinds) == ["commits", "issues_opened", "pull_requests_opened", "reviews"]
    assert all(kinds.values()) and sum(kinds.values()) == total
    # The commits of the app are commits, and no contribution.
    assert kinds["commits"] < summary["totals"]["commits"] == len(project.commits)
    monthly, weekday = review.overview
    assert monthly.title == "CONTRIBUTIONS PER MONTH"
    forks, forks_weekday = review.charts
    assert forks_weekday.title == "NEW FORKS PER WEEKDAY"
    assert forks_weekday.labels[0] == "Mon"
    assert sum(forks_weekday.values) == sum(forks.values)
    assert sum(monthly.values) == sum(weekday.values) == total
    labels = [tile.label for tile in review.tiles]
    assert review.side_last
    assert labels == ["PRs merged", "issues closed", "releases", "new stars", "new forks"]
    assert forks.title == "NEW FORKS PER MONTH"
    assert 0 < sum(forks.values) == review.tiles[-1].value < 40
    stars, contributors = review.curves
    assert 0 < stars.totals[-1] == review.tiles[-2].value < 90
    # Each contributor joins once, on the day of their first commit.
    assert contributors.totals[-1] == review.totals[0].value == 12
    assert contributors.totals[0] == len(
        {commit.login for commit in project.commits if commit.day == review.dates[0]}
        - {None, "sample-app[bot]"}
    )
    for curve in review.curves:
        assert len(curve.totals) == len(review.dates)
        assert list(curve.totals) == sorted(curve.totals)
    assert review.shares is not None and len(review.shares.rows) == repo_present.MAX_LANGUAGES
    assert [tile.label.split(" \N{MIDDLE DOT}")[0] for tile in review.totals] == [
        "contributors",
        "active days",
        "best day",
        "commits",
        "lines added",
    ]
    assert summary["totals"]["lines_added"] == sum(commit.additions for commit in project.commits)


def test_figures_are_compared_with_the_year_before() -> None:
    project = repo_reader.read(REPOSITORY)
    assert (project.pull_requests_merged_before, project.issues_closed_before) == (600, 280)
    review = repo_present.build(project, Options())
    figures = (*review.tiles, *review.totals)
    shown = {tile.label: change(tile.value, tile.previous) for tile in figures}
    assert shown["PRs merged"] == "\N{MINUS SIGN}10%"
    assert shown["issues closed"] == "+11%"
    # Nine people and an app the year before, twelve people now.
    assert shown["contributors"] == "+33%"
    assert [label for label, text in shown.items() if text] == [
        "PRs merged",
        "issues closed",
        "contributors",
    ]
    summary: Any = review.summary
    assert summary["totals"]["contributors_previous"] == 9
    assert summary["totals"]["issues_closed_previous"] == 280

    # Commits outside the same days a year earlier are not counted.
    moved = tuple(
        dataclasses.replace(commit, day=date(2024, 6, 1)) for commit in project.commits_before or ()
    )
    late = repo_present.build(dataclasses.replace(project, commits_before=moved), Options())
    assert late.totals[0].previous == 0


def test_a_change_is_a_percentage_or_a_multiple() -> None:
    assert change(112, 100) == "+12%"
    assert change(100, 100) == "+0%"
    assert change(62, 100) == "\N{MINUS SIGN}38%"
    assert change(0, 100) == "\N{MINUS SIGN}100%"
    assert change(1_098, 100) == "+998%"
    assert change(1_250, 100) == "12\N{MULTIPLICATION SIGN}"
    # Nothing to compare with.
    assert change(5, None) is None
    assert change(5, 0) is None


def test_other_people_are_named_only_on_request() -> None:
    project = repo_reader.read(REPOSITORY)
    review = repo_present.build(project, Options())
    assert review.ranking is None
    assert "sample-person" not in repr(review)
    assert "sample-person" not in json.dumps(review.summary)
    assert "top-contributors" not in review.summary["blocks"]  # type: ignore[operator]

    named = repo_present.build(project, Options(contributors=True))
    assert named.ranking is not None
    leads = [row.lead for row in named.ranking.rows]
    assert len(leads) == repo_present.MAX_CONTRIBUTORS
    counts = [row.figures[0][0] for row in named.ranking.rows]
    assert counts == sorted(counts, reverse=True)


def test_apps_are_not_contributors() -> None:
    project = repo_reader.read(REPOSITORY)
    assert any(commit.login == "sample-app[bot]" for commit in project.commits)
    review = repo_present.build(project, Options(contributors=True))
    assert review.totals[0].label == "contributors"
    assert review.totals[0].value == 12
    assert "[bot]" not in repr(review.ranking)


def test_file_without_stars_or_counts_skips_them(save: Save) -> None:
    pages = documents(days=60)[:-3]
    for page in pages[:-2]:
        del page["data"]["issuesClosed"]
        del page["data"]["issuesClosedBefore"]
        del page["data"]["pullRequestsMergedBefore"]
        del page["data"]["repository"]["releases"]
    review = repo_present.build(repo_reader.read(save(pages)), Options())
    assert [tile.label for tile in review.tiles] == ["PRs merged"]
    assert [chart.title for chart in review.overview] == [
        "CONTRIBUTIONS PER WEEK",
        "CONTRIBUTIONS PER WEEKDAY",
    ]
    assert review.charts == ()
    assert [curve.label for curve in review.curves] == ["CONTRIBUTORS"]
    assert [block for block, _ in review.skipped] == [
        "forks",
        "issues",
        "previous-year",
        "releases",
        "stars",
    ]
    for screen in PAGES:
        assert_edges_clear(Card(review, screen).frame())


def test_missing_pages_and_long_release_lists_warn(save: Save) -> None:
    pages = documents()
    del pages[1]
    review = repo_present.build(repo_reader.read(save(pages)), Options())
    assert any("--paginate" in warning for warning in review.warnings)

    pages = documents()
    listed = pages[0]["data"]["repository"]["releases"]["nodes"]
    listed[:] = [{"isDraft": False, "publishedAt": "2026-12-01T00:00:00Z"}] * 100
    review = repo_present.build(repo_reader.read(save(pages)), Options())
    assert any("100 releases" in warning for warning in review.warnings)
    # A full list that reaches back before the period is complete.
    listed[-1] = {"isDraft": False, "publishedAt": "2025-06-01T00:00:00Z"}
    review = repo_present.build(repo_reader.read(save(pages)), Options())
    assert review.warnings == ()


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda pages: pages[0]["data"].pop("repository"), "unrecognized GitHub file"),
        (
            lambda pages: [
                page["data"]["repository"].pop("defaultBranchRef") for page in pages[:-5]
            ],
            "unrecognized GitHub file",
        ),
        (
            lambda pages: [history(page).update(nodes=[]) for page in pages[:-5]],
            "no commits",
        ),
        (
            lambda pages: history(pages[0])["nodes"][0].update(committedDate="SENTINEL-DATA"),
            "committedDate: unreadable date",
        ),
        (
            lambda pages: history(pages[0])["nodes"][0].update(additions="SENTINEL-DATA"),
            "additions: unreadable value",
        ),
        (
            lambda pages: pages[1]["data"]["repository"].update(nameWithOwner="other/thing"),
            "different repositories",
        ),
        (
            lambda pages: pages[-3]["data"]["repository"]["stargazers"]["edges"][0].update(
                starredAt=7
            ),
            "starredAt: unreadable date",
        ),
        (
            lambda pages: pages[-2]["data"]["repository"]["forks"]["nodes"][0].update(
                createdAt="SENTINEL-DATA"
            ),
            "createdAt: unreadable date",
        ),
    ],
)
def test_damaged_files_are_refused_without_quoting_them(
    save: Save, damage: Callable[[list[dict[str, Any]]], object], message: str
) -> None:
    pages = documents(days=60)
    damage(pages)
    with pytest.raises(InputError) as caught:
        repo_reader.read(save(pages))
    assert message in str(caught.value)
    assert "SENTINEL" not in str(caught.value)


def test_a_file_without_pull_requests_or_issues_is_refused(save: Save) -> None:
    for missing in (-5, -4):
        pages = documents(days=60)
        del pages[missing]
        with pytest.raises(InputError) as caught:
            repo_reader.read(save(pages))
        assert "no pull requests or issues" in str(caught.value)


def test_contributions_are_those_of_people(save: Save) -> None:
    def account(login: str, kind: str = "User") -> dict[str, str]:
        return {"__typename": kind, "login": login}

    def review(author: dict[str, str] | None, day: str | None) -> dict[str, object]:
        return {"author": author, "submittedAt": day and f"{day}T10:00:00Z"}

    pages = documents(days=60)
    commits = sum(
        1
        for page in pages[:-5]
        for node in history(page)["nodes"]
        if (node["author"]["user"] or {}).get("login") != "sample-app[bot]"
    )
    listed = [
        review(account("b"), "2026-01-05"),
        # The author's own reply, an app, an account that is gone, one being
        # written, and one of another year.
        review(account("a"), "2026-01-06"),
        review(account("helper", "Bot"), "2026-01-06"),
        review(None, "2026-01-07"),
        review(account("b"), None),
        review(account("b"), "2025-12-30"),
    ]
    pages[-5]["data"]["repository"]["pullRequests"]["nodes"] = [
        {
            "author": account("a"),
            "createdAt": "2026-01-04T10:00:00Z",
            "reviews": {"nodes": listed, "totalCount": 6},
        },
        {
            "author": account("helper", "Bot"),
            "createdAt": "2026-01-04T10:00:00Z",
            "reviews": {"nodes": [review(account("a"), "2026-01-08")], "totalCount": 101},
        },
        # Opened the year before, and reviewed in this one.
        {
            "author": account("a"),
            "createdAt": "2025-12-01T10:00:00Z",
            "reviews": {"nodes": [review(account("b"), "2026-01-09")], "totalCount": 1},
        },
    ]
    pages[-4]["data"]["repository"]["issues"]["nodes"] = [
        {"author": account("a"), "createdAt": "2026-01-10T10:00:00Z"},
        {"author": None, "createdAt": "2026-01-10T10:00:00Z"},
        {"author": account("helper[bot]"), "createdAt": "2026-01-10T10:00:00Z"},
        {"author": account("a"), "createdAt": "2025-06-01T10:00:00Z"},
    ]
    built = repo_present.build(repo_reader.read(save(pages)), Options())
    summary: Any = built.summary
    assert summary["totals"]["contributions_by_kind"] == {
        "commits": commits,
        "issues_opened": 2,
        "pull_requests_opened": 1,
        "reviews": 4,
    }
    assert built.counter is not None and built.counter.value == commits + 7
    assert any("100 reviews" in warning for warning in built.warnings)
    # No account of a pull request, an issue or a review is kept.
    assert "helper" not in repr(built)


def test_period_reaches_the_last_day_that_was_asked_for(save: Save) -> None:
    quiet = documents(days=200)
    short = repo_present.build(repo_reader.read(save(quiet)), Options())
    assert short.period[1] < date(2026, 8, 1)
    assert short.title == "GitHub 2026 In Review"
    asked = {"data": {"fetched": {"until": "2026-12-31"}}}
    project = repo_reader.read(save([*quiet, asked]))
    assert project.until == date(2026, 12, 31)
    whole = repo_present.build(project, Options())
    assert whole.period == (date(2026, 1, 1), date(2026, 12, 31))
    assert whole.title == "GitHub 2026 Year In Review"
    # Nothing is added to the figures: the days after the last commit are empty.
    assert whole.counter is not None and short.counter is not None
    assert whole.counter.value == short.counter.value
    for page in PAGES:
        assert_edges_clear(Card(whole, page).frame())
    with pytest.raises(InputError, match="until: unreadable date"):
        repo_reader.read(save([*quiet, {"data": {"fetched": {"until": "soon"}}}]))


def test_a_file_above_the_limit_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "repository.json"
    with open(path, "wb") as stream:
        stream.truncate(repo_reader.MAX_FILE_BYTES + 1)
    with pytest.raises(InputError, match="200 MB"):
        repo_reader.read(path)
    # A large repository has more to say than one person.
    assert repo_reader.MAX_FILE_BYTES > reader.MAX_FILE_BYTES


def test_not_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "repository.json"
    path.write_text('{"data": SENTINEL-DATA', encoding="utf-8")
    with pytest.raises(InputError) as caught:
        repo_reader.read(path)
    assert str(caught.value) == "repository file is not readable JSON"


def test_a_full_file_draws_every_block_and_nothing_overflows() -> None:
    project = repo_reader.read(REPOSITORY)
    full = repo_present.build(project, Options(contributors=True, photo=True))
    assert sorted(full.summary["blocks"]) == sorted(repo_present.BLOCKS)  # type: ignore[call-overload]
    assert list(repo_present.BLOCKS) == sorted(repo_present.BLOCKS)
    for page in PAGES:
        assert_edges_clear(Card(full, page, make_photo()).frame())


def test_large_figures_fit(save: Save) -> None:
    review = repo_present.build(
        repo_reader.read(save(documents(scale=97_531))), Options(contributors=True)
    )
    for page in PAGES:
        assert_edges_clear(Card(review, page).frame())


def test_cli_writes_the_card(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert run("github-repository", REPOSITORY, out, "--summary", "--theme", "light") == cli.EXIT_OK
    stem = "github-example-org-sample-repository-2026-light"
    data = (out / f"{stem}.gif").read_bytes()
    assert data[:6] == b"GIF89a"
    assert len(data) <= MAX_GIF_BYTES
    summary = json.loads((out / f"{stem}.json").read_text(encoding="utf-8"))
    assert summary["source"] == "github-repository"
    assert summary["top_contributors"] == []
    printed = capsys.readouterr()
    # The name of the repository is printed only as part of the name of the files.
    shown = (printed.out + printed.err).replace(str(tmp_path), "").replace(stem, "")
    assert "sample" not in shown
    assert encode.FRAME_MS > 0
