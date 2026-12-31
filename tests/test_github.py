"""The GitHub source: reading a contributions file and laying it out."""

import dataclasses
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from make_fixtures import FIXTURES, github_document, save_json
from test_render import MAX_GIF_BYTES, assert_edges_clear

from year_wrap import cli, encode, render
from year_wrap.errors import InputError
from year_wrap.github import present, reader
from year_wrap.github.present import Options
from year_wrap.render import GROWTH, INTRO, PAGES, STATS, Card
from year_wrap.text import LOCALES

GITHUB = FIXTURES / "github.json"
WORST = FIXTURES / "github-worst-case.json"

type Save = Callable[[object], Path]


@pytest.fixture
def save(tmp_path: Path) -> Save:
    def _save(document: object) -> Path:
        path = tmp_path / "input" / "github.json"
        path.parent.mkdir(exist_ok=True)
        save_json(document, path)
        return path

    return _save


def collection(document: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = document["data"]["viewer"]["contributionsCollection"]
    return found


def run(*arguments: object) -> int:
    return cli.main([str(argument) for argument in arguments])


def test_fixture_is_read() -> None:
    contributions = reader.read(GITHUB)
    assert len(contributions.days) == 365
    assert contributions.days[0][0] == date(2026, 1, 1)
    assert contributions.days[-1][0] == date(2026, 12, 31)
    assert contributions.calendar_total == sum(count for _, count in contributions.days)
    assert contributions.name == "Jane Example"
    assert contributions.login == "jane-example"
    assert len(contributions.repositories) == 8
    assert sum(repository.private for repository in contributions.repositories) == 2


def test_other_shapes_of_the_same_answer(save: Save) -> None:
    document = github_document(days=30)
    expected = reader.read(save(document))
    member = document["data"]["viewer"]  # type: ignore[index]
    # A query for a named user, and the member object on its own.
    merged = document["data"]["pullRequestsMerged"]  # type: ignore[index]
    assert reader.read(save({"data": {"pullRequestsMerged": merged, "user": member}})) == expected
    # The member alone lacks the count of the search beside it.
    alone = dataclasses.replace(expected, pull_requests_merged=None)
    assert reader.read(save(member)) == alone


def test_totals_left_out_of_the_query_count_as_zero(save: Save) -> None:
    document: dict[str, Any] = github_document(days=30)
    del collection(document)["totalIssueContributions"]
    for listing in reader._BY_REPOSITORY:
        del collection(document)[listing]
    del document["data"]["viewer"]["bio"]
    del document["data"]["viewer"]["company"]
    contributions = reader.read(save(document))
    assert contributions.issues == 0
    assert contributions.repositories == ()
    assert contributions.bio is None
    assert contributions.company is None
    review = present.build(contributions, Options())
    assert review.workplace is None
    assert "workplace" not in review.summary["blocks"]  # type: ignore[operator]


def test_repository_not_marked_public_is_private(save: Save) -> None:
    document: dict[str, Any] = github_document(days=30, private_repositories=0, repositories=2)
    del collection(document)["commitContributionsByRepository"][0]["repository"]["isPrivate"]
    contributions = reader.read(save(document))
    assert [repository.private for repository in contributions.repositories] == [True, False]


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda c: c.pop("contributionCalendar"), "unrecognized GitHub file"),
        (lambda c: c["contributionCalendar"].update(weeks=[]), "no days"),
        (
            lambda c: c["contributionCalendar"]["weeks"][1]["contributionDays"].pop(2),
            "not consecutive",
        ),
        (
            lambda c: c["contributionCalendar"]["weeks"][1]["contributionDays"][2].update(
                date="SENTINEL-DATA"
            ),
            "contributionCalendar: unreadable date",
        ),
        (
            lambda c: c["contributionCalendar"]["weeks"][1]["contributionDays"][2].update(
                contributionCount="SENTINEL-DATA"
            ),
            "contributionCount: unreadable value",
        ),
        (
            lambda c: c["contributionCalendar"]["weeks"][1]["contributionDays"].append(
                dict(c["contributionCalendar"]["weeks"][1]["contributionDays"][0])
            ),
            "more than once",
        ),
        (lambda c: c.update(totalCommitContributions=-5), "totalCommitContributions"),
        (
            lambda c: c["commitContributionsByRepository"][0]["repository"].update(nameWithOwner=7),
            "unreadable repository name",
        ),
    ],
)
def test_unusable_files_are_pointed_at_not_quoted(
    damage: Callable[[dict[str, Any]], object],
    message: str,
    save: Save,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    document: dict[str, Any] = github_document(days=30)
    damage(collection(document))
    path = save(document)
    with pytest.raises(InputError, match=message) as caught:
        reader.read(path)
    assert "SENTINEL" not in str(caught.value)

    out = tmp_path / "out"
    assert run("github-profile", path, out) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert "SENTINEL" not in captured.err
    assert not out.exists()


def test_not_json_and_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "github.json"
    path.write_text("SENTINEL-DATA, not JSON")
    with pytest.raises(InputError) as caught:
        reader.read(path)
    assert str(caught.value) == "contributions file is not readable JSON"
    with pytest.raises(InputError, match="not found"):
        reader.read(tmp_path / "missing.json")


def test_figures() -> None:
    contributions = reader.read(GITHUB)
    review = present.build(contributions, Options())
    counts = [count for _, count in contributions.days]
    assert review.brand == "GitHub"
    assert review.title == "GitHub 2026 Year In Review"
    assert review.counter is not None and review.counter.value == sum(counts)
    assert review.curve is not None and review.curve.totals[-1] == sum(counts)
    assert review.bucket_kind == "month"
    assert len(review.divisions) == 12
    assert sum(review.charts[0].values) == sum(counts)
    assert [tile.label for tile in review.totals] == [
        "PRs reviewed",
        "PRs opened",
        "PRs merged",
        "commits",
        "issues",
        "private",
    ]
    assert review.totals[3].value == contributions.commits
    by_label = {tile.label.split(" \N{MIDDLE DOT}")[0]: tile.value for tile in review.tiles}
    assert by_label["active days"] == sum(1 for count in counts if count)
    assert by_label["best day"] == max(counts)
    assert by_label["repositories"] == 8
    # Repositories created are in the summary only: next to those contributed to
    # they read as a part of them, which they are not.
    assert "new repositories" not in by_label
    assert review.summary["totals"]["repositories_created"] == 6  # type: ignore[index]
    assert review.totals[2].value == contributions.pull_requests_merged == int(sum(counts) * 0.09)
    # The longest streak, worked out the slow way.
    runs = "".join("x" if count else " " for count in counts).split()
    assert by_label["day streak"] == max(len(run) for run in runs)
    assert review.name == "Jane Example"
    assert review.description == contributions.bio
    assert review.workplace == contributions.company == "Sample Works"
    assert review.warnings == ()
    assert review.skipped == ()


@pytest.mark.parametrize(
    ("start", "days", "title"),
    [
        (date(2026, 1, 1), 365, "GitHub 2026 Year In Review"),
        (date(2026, 3, 1), 80, "GitHub 2026 In Review"),
        # A few days of the year before do not change the name of the year.
        (date(2025, 12, 1), 365, "GitHub 2026 Year In Review"),
        (date(2025, 11, 30), 365, "GitHub 2025\N{EN DASH}2026 Year In Review"),
        (date(2025, 7, 1), 365, "GitHub 2025\N{EN DASH}2026 Year In Review"),
    ],
)
def test_title_names_the_year(start: date, days: int, title: str) -> None:
    review = present.build(reader.parse(github_document(days=days, start=start)), Options())
    assert review.title == title
    assert_edges_clear(Card(review, INTRO).frame())


def test_private_repositories_are_never_named() -> None:
    contributions = reader.read(GITHUB)
    review = present.build(contributions, Options())
    assert review.ranking is not None
    leads = [row.lead for row in review.ranking.rows]
    assert len(leads) == present.MAX_REPOSITORIES == 3
    assert all(lead.startswith("example-org/") for lead in leads)
    counts = [row.figures[0][0] for row in review.ranking.rows]
    assert counts == sorted(counts, reverse=True)
    # Neither the card's model nor the summary holds a private name.
    assert "secret-project" not in repr(review)
    assert "secret-project" not in json.dumps(review.summary)


def test_private_repositories_do_not_fill_a_short_list(save: Save) -> None:
    # Ten repositories, two of them public: the list has two rows, not three.
    document = github_document(days=40, private_repositories=8, repositories=10)
    review = present.build(reader.read(save(document)), Options())
    assert review.ranking is not None
    leads = [row.lead for row in review.ranking.rows]
    assert len(leads) == 2
    assert all(lead.startswith("example-org/") for lead in leads)
    assert "secret-project" not in repr(review) + json.dumps(review.summary)


def test_every_kind_of_contribution_counts_for_a_repository(save: Save) -> None:
    def entry(name: str, count: int, private: bool = False) -> dict[str, object]:
        return {
            "contributions": {"totalCount": count},
            "repository": {"isPrivate": private, "nameWithOwner": name},
        }

    document: dict[str, Any] = github_document(days=40, repositories=0)
    collection(document).update(
        commitContributionsByRepository=[entry("a/commits", 10), entry("a/mixed", 4)],
        issueContributionsByRepository=[entry("a/mixed", 3), entry("a/unclear", 50)],
        pullRequestContributionsByRepository=[entry("a/mixed", 2)],
        pullRequestReviewContributionsByRepository=[
            entry("a/mixed", 5),
            entry("a/reviews", 1),
            # Private in one list is private in all.
            entry("a/unclear", 1, private=True),
        ],
    )
    review = present.build(reader.read(save(document)), Options())
    assert review.ranking is not None
    assert [(row.lead, row.figures) for row in review.ranking.rows] == [
        ("a/mixed", ((14, " contributions"),)),
        ("a/commits", ((10, " contributions"),)),
        ("a/reviews", ((1, " contribution"),)),
    ]
    assert [tile.value for tile in review.tiles if tile.label == "repositories"] == [4]
    assert review.warnings == ()


def test_file_without_the_newer_counts_skips_their_blocks(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    del document["data"]["pullRequestsMerged"]
    contributions = reader.read(save(document))
    review = present.build(contributions, Options())
    assert [block for block, _ in review.skipped] == ["pull-requests-merged"]
    assert "PRs merged" not in [tile.label for tile in review.totals]


def test_a_count_of_zero_is_shown(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    document["data"]["pullRequestsMerged"]["issueCount"] = 0
    review = present.build(reader.read(save(document)), Options())
    assert ("PRs merged", 0) in [(tile.label, tile.value) for tile in review.totals]
    assert review.skipped == ()


def test_a_count_of_one_takes_the_singular(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    document["data"]["pullRequestsMerged"]["issueCount"] = 1
    collection(document)["totalIssueContributions"] = 1
    collection(document)["totalPullRequestContributions"] = 1
    review = present.build(reader.read(save(document)), Options())
    shown = [(tile.label, tile.value) for tile in review.totals]
    assert ("issue", 1) in shown
    # These two keep one form for every count.
    assert ("PRs merged", 1) in shown
    assert ("PRs opened", 1) in shown


def test_private_contributions_are_a_number_only(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    collection(document)["restrictedContributionsCount"] = 37
    review = present.build(reader.read(save(document)), Options())
    assert (review.totals[-1].label, review.totals[-1].value) == ("private", 37)
    # None, or an older file that does not say: no figure.
    for change in ({"restrictedContributionsCount": 0}, None):
        if change is None:
            del collection(document)["restrictedContributionsCount"]
        else:
            collection(document).update(change)
        review = present.build(reader.read(save(document)), Options())
        assert review.totals[-1].label == "issues"
        assert "private" not in review.summary["blocks"]  # type: ignore[operator]


def test_private_names_have_no_effect_on_any_output(save: Save) -> None:
    def outputs(rename: bool) -> tuple[str, str, list[bytes]]:
        document: dict[str, Any] = github_document(days=100, private_repositories=6)
        for listing in reader._BY_REPOSITORY:
            for entry in collection(document)[listing]:
                repository = entry["repository"]
                if rename and repository["isPrivate"]:
                    repository["nameWithOwner"] = "other/" + repository["nameWithOwner"][::-1]
        review = present.build(reader.read(save(document)), Options())
        frames = [Card(review, page).frame().tobytes() for page in PAGES]
        return repr(review), json.dumps(review.summary), frames

    assert outputs(rename=False) == outputs(rename=True)


def test_a_number_looks_the_same_on_every_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    review = present.build(reader.parse(github_document(scale=5)), Options())
    assert review.counter is not None and review.counter.value == 4_660
    drawn: list[str] = []

    def record(_draw: object, _position: object, text: str, **_style: object) -> None:
        drawn.append(text)

    monkeypatch.setattr(render, "_text", record)
    Card(review, INTRO).frame()
    # The headline figure is drawn letter by letter.
    assert "4.7k" in "".join(drawn)
    drawn.clear()
    for page in (GROWTH, STATS):
        Card(review, page).frame()
    assert "4.7k" in drawn
    # No figure is written in full from 1,000 up.
    assert not [text for text in drawn if text.replace(",", "").isdigit() and len(text) > 3]


def test_languages_are_weighted_by_contributions(save: Save) -> None:
    def entry(name: str, count: int, language: str | None, private: bool) -> dict[str, object]:
        return {
            "contributions": {"totalCount": count},
            "repository": {
                "isPrivate": private,
                "nameWithOwner": name,
                "primaryLanguage": {"name": language} if language else None,
            },
        }

    document: dict[str, Any] = github_document(days=40, repositories=0)
    listed = [
        entry("a/one", 500, "Python", False),
        entry("a/two", 124, "Python", True),
        entry("a/three", 375, "Go", False),
        # No language: left out of the whole. One contribution: 0.1%.
        entry("a/four", 9_000, None, False),
        entry("a/five", 1, "C", False),
    ]
    collection(document)["commitContributionsByRepository"] = listed
    review = present.build(reader.read(save(document)), Options())
    assert review.shares is not None
    assert review.shares.rows == (("Python", 624), ("Go", 375), ("C", 1))
    assert_edges_clear(Card(review, GROWTH).frame())


def test_a_repository_counts_for_its_first_three_languages(save: Save) -> None:
    def entry(name: str, count: int, private: bool, **sizes: int) -> dict[str, object]:
        edges = [{"node": {"name": language}, "size": size} for language, size in sizes.items()]
        return {
            "contributions": {"totalCount": count},
            "repository": {
                "isPrivate": private,
                "languages": {"edges": edges},
                "nameWithOwner": name,
            },
        }

    document: dict[str, Any] = github_document(days=40, repositories=0)
    collection(document)["commitContributionsByRepository"] = [
        # Shared by bytes of code: 300 for Python, 100 for Go.
        entry("a/one", 400, False, Python=750, Go=250),
        # A private repository counts too. The fourth language is left out,
        # so 600 is shared among three: 300, 200 and 100.
        entry("a/two", 600, True, Shell=1, Go=30, Rust=20, C=10),
        entry("a/three", 9_000, False),
    ]
    review = present.build(reader.read(save(document)), Options())
    assert review.shares is not None
    assert review.shares.rows == (("Go", 400), ("Python", 300), ("Rust", 200), ("C", 100))
    assert "a/two" not in repr(review)


def test_file_without_languages_skips_the_block(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    for listing in reader._BY_REPOSITORY:
        for entry in collection(document)[listing]:
            del entry["repository"]["languages"]
    review = present.build(reader.read(save(document)), Options())
    assert review.shares is None
    assert [block for block, _ in review.skipped] == ["languages"]


def test_weekdays_add_up_from_monday() -> None:
    contributions = reader.read(GITHUB)
    chart = present.build(contributions, Options()).charts[1]
    assert chart.labels == ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    # The year starts on a Thursday, so the first Monday is its fifth day.
    counts = [count for _, count in contributions.days]
    assert contributions.days[4][0] == date(2026, 1, 5)
    assert chart.values[0] == sum(counts[4::7])
    assert sum(chart.values) == sum(counts)


def test_file_with_commits_only_is_warned_about(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    for listing in reader._BY_REPOSITORY[1:]:
        del collection(document)[listing]
    contributions = reader.read(save(document))
    review = present.build(contributions, Options())
    assert review.ranking is not None
    assert len(review.warnings) == 1
    assert "undercounted" in review.warnings[0]


def test_query_in_the_script_asks_for_every_list() -> None:
    root = Path(__file__).parent.parent
    script = (root / "src" / "year_wrap" / "github" / "github-data.sh").read_text(encoding="utf-8")
    for listing in reader._BY_REPOSITORY:
        assert f"{listing}(maxRepositories: 100)" in script
    assert "      totalRepositoryContributions\n" in script
    assert '-f merged="author:@me is:pr is:merged merged:' in script
    assert "year-wrap github-script | sh -s -- profile 2026" in (root / "README.md").read_text(
        encoding="utf-8"
    )


def test_script_command_prints_the_bundled_script(
    capfdbinary: pytest.CaptureFixture[bytes],
) -> None:
    root = Path(__file__).parent.parent
    script = (root / "src" / "year_wrap" / "github" / "github-data.sh").read_bytes()
    assert cli.main(["github-script"]) == 0
    assert capfdbinary.readouterr().out == script
    assert b"\r" not in script


def test_no_public_repository_is_reported(save: Save) -> None:
    document = github_document(days=40, private_repositories=3, repositories=3)
    review = present.build(reader.read(save(document)), Options())
    assert review.ranking is None
    assert review.skipped == (
        ("top-repositories", "no public repository with contributions in the file"),
    )
    assert review.bucket_kind == "week"


def test_typed_name_and_description_replace_those_in_the_file() -> None:
    contributions = reader.read(GITHUB)
    typed = present.build(contributions, Options(description="Typed line", name="J. Example"))
    assert (typed.name, typed.description) == ("J. Example", "Typed line")
    login_only = present.build(dataclasses.replace(contributions, name=None), Options())
    assert login_only.name == "jane-example"


def test_a_full_file_draws_every_block() -> None:
    full = present.build(reader.read(GITHUB), Options(photo=True))
    assert sorted(full.summary["blocks"]) == sorted(present.BLOCKS)  # type: ignore[call-overload]
    assert list(present.BLOCKS) == sorted(present.BLOCKS)


def test_stated_total_that_differs_warns_without_numbers(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40)
    collection(document)["contributionCalendar"]["totalContributions"] += 7
    review = present.build(reader.read(save(document)), Options())
    assert len(review.warnings) == 1
    assert not any(character.isdigit() for character in review.warnings[0])


@pytest.mark.parametrize("theme", sorted(render.THEMES))
@pytest.mark.parametrize("code", sorted(LOCALES))
def test_worst_case_fits_in_every_locale_and_theme(code: str, theme: str) -> None:
    options = Options(
        description="A description that is far too long to fit on the two lines it is given " * 3,
        locale=code,
        name="Wolfeschlegelsteinhausenbergerdorff Wolfeschlegelsteinhausenbergerdorff the Elder",
        theme=theme,
    )
    review = present.build(reader.read(WORST), options)
    for page in PAGES:
        card = Card(review, page)
        assert card.content_bottom <= card.bottom
        for moment in (0.0, 0.5, 1.0):
            assert_edges_clear(card.frame(moment))


def test_long_repository_name_is_cut_short(save: Save) -> None:
    document: dict[str, Any] = github_document(days=40, private_repositories=0, repositories=2)
    listed = collection(document)["commitContributionsByRepository"]
    long_name = "an-organization-with-a-long-name/" + "repository-" * 8
    listed[0]["repository"]["nameWithOwner"] = long_name
    review = present.build(reader.read(save(document)), Options())
    assert_edges_clear(Card(review, STATS).frame())


def test_screens_differ_and_carry_the_github_title() -> None:
    review = present.build(reader.read(GITHUB), Options())
    frames = {page: Card(review, page).frame().tobytes() for page in (INTRO, GROWTH, STATS)}
    assert len(set(frames.values())) == 3
    linkedin_titled = dataclasses.replace(review, brand="LinkedIn")
    assert Card(linkedin_titled, INTRO).frame().tobytes() != frames[INTRO]


def test_footer_names_the_title_then_the_site(monkeypatch: pytest.MonkeyPatch) -> None:
    review = present.build(reader.read(GITHUB), Options())
    drawn: list[str] = []
    monkeypatch.setattr(render, "_text", lambda _d, _p, text, **_s: drawn.append(text))
    for page in PAGES:
        drawn.clear()
        Card(review, page).frame()
        assert drawn[-1] == "GitHub 2026 Year In Review \N{BULLET} https://year-wrap.github.io"


def test_gif_is_deterministic_and_small() -> None:
    review = present.build(reader.read(WORST), Options())
    first = encode.gif([Card(review, page) for page in PAGES])
    second = encode.gif([Card(review, page) for page in PAGES])
    assert first == second
    assert len(first) <= MAX_GIF_BYTES


def test_command_writes_files_named_after_the_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert run("github-profile", GITHUB, out, "--summary", "--theme", "light") == 0
    assert sorted(path.name for path in out.iterdir()) == [
        "github-jane-example-2026-light.gif",
        "github-jane-example-2026-light.json",
    ]
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.splitlines() == [
        "read: contributions file recognized",
        "locale: en",
        f"wrote: {out / 'github-jane-example-2026-light.gif'}",
        f"wrote: {out / 'github-jane-example-2026-light.json'}",
    ]
    text = (out / "github-jane-example-2026-light.json").read_text()
    summary = json.loads(text)
    assert summary["source"] == "github"
    assert summary["ai_generated"] is False
    assert summary["period"] == {"from": "2026-01-01", "to": "2026-12-31"}
    assert (
        sum(bucket["contributions"] for bucket in summary["buckets"])
        == (summary["totals"]["contributions"])
    )
    # No name, login, bio or repository name, and nothing of the private ones.
    for absent in (
        "Jane",
        "jane-example",
        "Maintainer",
        "Sample Works",
        "example-org",
        "secret",
        "avatars",
    ):
        assert absent not in text

    # A second run for the same year and theme asks for --force.
    assert run("github-profile", GITHUB, out, "--theme", "light") == 2
    assert "--force" in capsys.readouterr().err
    assert run("github-profile", GITHUB, out, "--theme", "light", "--force") == 0


def test_command_prints_nothing_from_the_file(
    save: Save, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document: dict[str, Any] = github_document(days=40, start=date(1987, 3, 1))
    member = document["data"]["viewer"]
    member.update(
        bio="SENTINEL-DATA-BIO",
        company="SENTINEL-DATA-COMPANY",
        login="SENTINEL-DATA-LOGIN",
        name="SENTINEL-DATA-NAME",
    )
    for listing in reader._BY_REPOSITORY:
        for entry in collection(document)[listing]:
            entry["repository"]["nameWithOwner"] = "SENTINEL-DATA/REPOSITORY"
    out = tmp_path / "out"
    assert run("github-profile", save(document), out, "--summary") == 0
    captured = capsys.readouterr()
    # The name on the card and the year, in the name of the output file, are
    # the values a run prints.
    stem = "github-sentinel-data-name-1987-"
    assert stem in captured.out
    printed = (captured.out + captured.err).replace(stem, "github-NAME-YEAR-")
    assert "SENTINEL" not in printed.upper()
    assert "1987" not in printed
    for written in out.iterdir():
        assert b"SENTINEL" not in written.read_bytes(), written.name


@pytest.mark.parametrize(
    "arguments",
    [
        ["github-profile"],
        ["github-profile", "FILE", "OUT", "--cpm", "5"],
        ["github-profile", "FILE", "OUT", "--locale", "xx"],
        ["github-profile", "FILE", "OUT", "--theme", "sepia"],
    ],
)
def test_usage_errors_exit_2(
    arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    replaced = [{"FILE": str(GITHUB), "OUT": str(out)}.get(item, item) for item in arguments]
    assert cli.main(replaced) == 2
    assert not out.exists()
    assert capsys.readouterr().out == ""
