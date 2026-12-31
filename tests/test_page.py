"""The LinkedIn page source: reading a content export and laying it out."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from make_fixtures import Grid, page_grids, save
from test_render import MAX_GIF_BYTES, assert_edges_clear

from year_wrap import cli
from year_wrap.errors import InputError
from year_wrap.linkedin import page_present, page_reader
from year_wrap.linkedin.page_present import Options
from year_wrap.render import PAGES, Card


def write(tmp_path: Path, grids: dict[str, Grid]) -> Path:
    path = tmp_path / "input" / "page.xlsx"
    path.parent.mkdir(exist_ok=True)
    save(grids, path)
    return path


@pytest.fixture
def export(tmp_path: Path) -> Path:
    return write(tmp_path, page_grids())


def run(*arguments: object) -> int:
    return cli.main([str(argument) for argument in arguments])


def test_export_is_read(export: Path) -> None:
    content = page_reader.read(export)
    assert len(content.days) == 362
    assert content.days[0].day.isoformat() == "2026-01-01"
    assert content.days[40].reposts == -1
    assert content.posts is not None and len(content.posts) == 10
    assert all(post.created is not None for post in content.posts)


def test_figures_add_up(export: Path) -> None:
    content = page_reader.read(export)
    review = page_present.build(content, Options(name="Sample Page"))
    total = sum(day.impressions for day in content.days)
    assert review.counter is not None and review.counter.value == total
    assert review.curve is not None and review.curve.totals[-1] == total
    assert review.title == "LinkedIn 2026 Year In Review"
    monthly, weekday = review.charts
    assert sum(monthly.values) == sum(weekday.values) == total
    assert [tile.label for tile in review.totals] == ["reactions", "comments", "reposts", "clicks"]
    engagements = sum(day.engagements for day in content.days)
    assert sum(review.overview[0].values) == engagements == sum(t.value for t in review.totals)
    summary: Any = review.summary
    assert summary["totals"]["impressions_sponsored"] == sum(d.sponsored for d in content.days)
    assert review.tiles[0].percent
    assert review.tiles[0].value == round(engagements * 1000 / total)
    assert (review.tiles[-1].label, review.tiles[-1].value) == ("posts", 10)
    assert summary["totals"]["posts"] == 10


def test_posts_are_known_by_their_day_only(export: Path) -> None:
    review = page_present.build(page_reader.read(export), Options())
    assert review.ranking is not None
    assert len(review.ranking.rows) == page_present.MAX_POSTS
    counts = [row.figures[0][0] for row in review.ranking.rows]
    assert counts == sorted(counts, reverse=True)
    assert all(row.lead.endswith(", 2026") for row in review.ranking.rows)
    # The title, the link and the author of a post reach no output.
    assert "SENTINEL" not in repr(page_reader.read(export))
    assert "SENTINEL" not in repr(review)
    assert "SENTINEL" not in json.dumps(review.summary)


def test_export_without_posts_skips_them(tmp_path: Path) -> None:
    grids = page_grids(days=40)
    del grids["All posts"]
    review = page_present.build(page_reader.read(write(tmp_path, grids)), Options())
    assert review.ranking is None
    assert [block for block, _ in review.skipped] == ["posts", "top-posts"]
    assert review.summary["totals"]["posts"] == 0  # type: ignore[index]
    assert review.title == "LinkedIn 2026 In Review"


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda grids: grids.pop("Metrics"), "unrecognized page export"),
        (
            lambda grids: grids["Metrics"].__setitem__(1, ["Day", "Views"]),
            "unrecognized page export",
        ),
        (lambda grids: grids["Metrics"].pop(10), "not consecutive"),
        (
            lambda grids: grids["Metrics"][5].__setitem__(0, "SENTINEL-DATA"),
            "metrics.date: unreadable value at row 6",
        ),
        (
            lambda grids: grids["Metrics"][5].__setitem__(3, "SENTINEL-DATA"),
            "metrics.impressions (total): unreadable value at row 6",
        ),
        (
            lambda grids: grids["Metrics"][5].__setitem__(3, -4.0),
            "metrics.impressions (total): unreadable value at row 6",
        ),
        (
            lambda grids: grids["All posts"][3].__setitem__(9, "SENTINEL-DATA"),
            "all_posts.impressions: unreadable value at row 4",
        ),
    ],
)
def test_damaged_exports_are_refused_without_quoting_them(
    tmp_path: Path, damage: Any, message: str
) -> None:
    grids = page_grids(days=60)
    damage(grids)
    with pytest.raises(InputError) as caught:
        page_reader.read(write(tmp_path, grids))
    assert message in str(caught.value)
    assert "SENTINEL" not in str(caught.value)


def test_old_format_is_named(tmp_path: Path) -> None:
    path = tmp_path / "page.xls"
    path.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 64)
    with pytest.raises(InputError) as caught:
        page_reader.read(path)
    assert ".xlsx" in str(caught.value)


def test_every_block_can_be_hidden_and_nothing_overflows(export: Path) -> None:
    content = page_reader.read(export)
    everything = Options(description="A sample page.", name="Sample Page", photo=True)
    full = page_present.build(content, everything)
    assert sorted(full.summary["blocks"]) == sorted(page_present.BLOCKS)  # type: ignore[call-overload]
    for block in page_present.BLOCKS:
        review = page_present.build(
            content, dataclasses.replace(everything, hidden=frozenset({block}), photo=False)
        )
        assert block not in review.summary["blocks"]  # type: ignore[operator]
        for page in PAGES:
            assert_edges_clear(Card(review, page).frame())


def test_large_figures_fit(tmp_path: Path) -> None:
    content = page_reader.read(write(tmp_path, page_grids(scale=97_531)))
    review = page_present.build(content, Options(name="Sample Page"))
    for page in PAGES:
        assert_edges_clear(Card(review, page).frame())


def test_cli_writes_the_card(
    export: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert run("linkedin-page", export, out, "--name", "Sample Page", "--summary") == cli.EXIT_OK
    data = (out / "linkedin-sample-page-2026-dark.gif").read_bytes()
    assert data[:6] == b"GIF89a"
    assert len(data) <= MAX_GIF_BYTES
    summary = json.loads((out / "linkedin-sample-page-2026-dark.json").read_text(encoding="utf-8"))
    assert summary["source"] == "linkedin-page"
    printed = capsys.readouterr()
    assert "SENTINEL" not in printed.out + printed.err
    # The name is printed only as part of the name of the files.
    shown = (printed.out + printed.err).replace("linkedin-sample-page-2026-", "")
    assert "sample" not in shown.casefold()


def test_cli_blocks_match() -> None:
    assert cli.PAGE_BLOCKS == page_present.BLOCKS
    assert list(page_present.BLOCKS) == sorted(page_present.BLOCKS)
