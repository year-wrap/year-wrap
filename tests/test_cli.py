"""The command line."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import Build

from year_wrap import cli
from year_wrap.linkedin import aggregate

NAMED = "AggregateAnalytics_Jane Example_2026-01-01_2026-12-31.xlsx"
QUIET = ["--hide", "name"]


def run(*arguments: object) -> int:
    return cli.main([str(argument) for argument in arguments])


def test_render_writes_one_gif_and_reports_its_path(
    build: Build, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "new" / "nested"
    assert run("linkedin-profile", build(NAMED), out) == 0
    assert [path.name for path in out.iterdir()] == ["linkedin-jane-example-2026-dark.gif"]
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.splitlines() == [
        "read: export recognized, schema version 1",
        "locale: en",
        f"wrote: {out / 'linkedin-jane-example-2026-dark.gif'}",
    ]


def test_name_comes_from_the_file_name(
    build: Build, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named, plain = tmp_path / "named", tmp_path / "plain"
    assert run("linkedin-profile", build(NAMED), named) == 0
    assert "skipped" not in capsys.readouterr().out
    # A file name outside LinkedIn's pattern gives no name, and the tool says so.
    assert run("linkedin-profile", build("export.xlsx"), plain) == 0
    assert "skipped: name (not in the file name; pass --name to add one)" in (
        capsys.readouterr().out
    )
    assert (named / "linkedin-jane-example-2026-dark.gif").read_bytes() != (
        plain / "linkedin-2026-dark.gif"
    ).read_bytes()

    # A typed name replaces the one in the file name, and fills in for a missing one.
    typed, filled = tmp_path / "typed", tmp_path / "filled"
    assert run("linkedin-profile", build(NAMED), typed, "--name", "Jane Example") == 0
    assert run("linkedin-profile", build("export.xlsx"), filled, "--name", "Jane Example") == 0
    assert (typed / "linkedin-jane-example-2026-dark.gif").read_bytes() == (
        named / "linkedin-jane-example-2026-dark.gif"
    ).read_bytes()
    assert (filled / "linkedin-jane-example-2026-dark.gif").read_bytes() == (
        named / "linkedin-jane-example-2026-dark.gif"
    ).read_bytes()
    assert "skipped" not in capsys.readouterr().out


def test_summary_flag_adds_the_summary(standard: Path, tmp_path: Path) -> None:
    assert run("linkedin-profile", standard, tmp_path, "--summary") == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "linkedin-2026-dark.gif",
        "linkedin-2026-dark.json",
    ]


def test_output_names_do_not_depend_on_the_input_name(build: Build, tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    assert run("linkedin-profile", build(NAMED), first, "--summary", *QUIET) == 0
    assert run("linkedin-profile", build("other.xlsx"), second, "--summary", *QUIET) == 0
    names = sorted(path.name for path in first.iterdir())
    assert names == sorted(path.name for path in second.iterdir())
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_existing_output_needs_force(
    standard: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "linkedin-2026-dark.gif").write_bytes(b"mine")
    assert run("linkedin-profile", standard, tmp_path, "--summary") == 2
    assert (tmp_path / "linkedin-2026-dark.gif").read_bytes() == b"mine"
    assert not (tmp_path / "linkedin-2026-dark.json").exists()
    assert "--force" in capsys.readouterr().err
    assert run("linkedin-profile", standard, tmp_path, "--summary", "--force") == 0
    assert (tmp_path / "linkedin-2026-dark.gif").read_bytes() != b"mine"


def test_unusable_input_exits_1_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    export = tmp_path / "export.xlsx"
    export.write_text("not a workbook")
    out = tmp_path / "out"
    assert run("linkedin-profile", export, out) == 1
    assert not out.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: export file is not a readable XLSX workbook\n"


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["linkedin-profile", "EXPORT", "OUT", "--cpm", "0"],
        ["linkedin-profile", "EXPORT", "OUT", "--currency", "dollars"],
        ["linkedin-profile", "EXPORT", "OUT", "--from", "01/02/2026"],
        ["linkedin-profile", "EXPORT", "OUT", "--hide", "everything"],
        ["linkedin-profile", "EXPORT", "OUT", "--locale", "xx"],
        ["linkedin-profile", "EXPORT", "OUT", "--name", " "],
        ["linkedin-profile", "EXPORT", "OUT", "--no-animation"],
        ["linkedin-profile", "EXPORT", "OUT", "--description", " "],
        ["linkedin-profile", "EXPORT", "OUT", "--description", "x" * 161],
        ["linkedin-profile", "EXPORT", "OUT", "--theme", "sepia"],
        ["linkedin-profile", "EXPORT", "OUT", "--topic", "A topic that is longer than allowed"],
        ["linkedin-profile", "EXPORT", "OUT", *["--topic", "Python"] * 7],
        ["linkedin-profile", "EXPORT", "OUT", "--year", "26"],
        ["linkedin-profile", "EXPORT", "OUT", "--year", "2026", "--to", "2026-02-01"],
        ["unknown"],
    ],
)
def test_usage_errors_exit_2(
    arguments: list[str], standard: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    replaced = [{"EXPORT": str(standard), "OUT": str(out)}.get(item, item) for item in arguments]
    assert cli.main(replaced) == 2
    assert not out.exists()
    assert capsys.readouterr().out == ""


def test_period_outside_the_export_exits_2(
    standard: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert run("linkedin-profile", standard, out, "--year", "2019") == 2
    assert not out.exists()
    assert capsys.readouterr().err == (
        "error: the period does not overlap the dates the export covers\n"
    )


def test_files_are_named_after_the_platform_and_the_name(
    build: Build, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def written(*options: str) -> list[str]:
        out = tmp_path / f"out-{len(list(tmp_path.iterdir()))}"
        assert run("linkedin-profile", build(NAMED), out, *options) == 0
        return [path.name for path in out.iterdir()]

    assert written() == ["linkedin-jane-example-2026-dark.gif"]
    # Letters and digits of any script are kept, in lower case; the rest is a hyphen.
    assert written("--name", "  Zoë O'Neil-Sm1th / ../Б  ") == [
        "linkedin-zoë-o-neil-sm1th-б-2026-dark.gif"
    ]
    assert written("--name", "x" * 70 + " y") == [f"linkedin-{'x' * 60}-2026-dark.gif"]
    # A card without a name has none in its file name.
    assert written("--hide", "name") == ["linkedin-2026-dark.gif"]
    assert written("--name", "!!!") == ["linkedin-2026-dark.gif"]
    assert "Jane" not in capsys.readouterr().out


def test_summary(build: Build, tmp_path: Path) -> None:
    assert run("linkedin-profile", build(NAMED), tmp_path, "--summary") == 0
    text = (tmp_path / "linkedin-jane-example-2026-dark.json").read_text()
    summary = json.loads(text)
    assert sorted(summary) == [
        "ai_generated",
        "blocks",
        "bucket_kind",
        "buckets",
        "locale",
        "period",
        "schema_version",
        "theme",
        "tool_version",
        "totals",
        "weekdays",
    ]
    assert sum(summary["weekdays"].values()) == summary["totals"]["impressions"]
    assert summary["ai_generated"] is False
    assert summary["period"] == {"from": "2026-01-01", "to": "2026-12-31"}
    assert sorted(summary["totals"]) == [
        "best_day",
        "daily_average_impressions",
        "engagement_rate_percent",
        "engagements",
        "impressions",
        "members_reached",
        "new_followers",
    ]
    assert (
        sum(bucket["new_followers"] for bucket in summary["buckets"])
        == (summary["totals"]["new_followers"])
    )
    assert (
        sum(bucket["impressions"] for bucket in summary["buckets"])
        == (summary["totals"]["impressions"])
    )
    assert (
        sum(bucket["engagements"] for bucket in summary["buckets"])
        == (summary["totals"]["engagements"])
    )
    assert "name" in summary["blocks"]
    # No post URL, path, name or time of the run.
    for absent in ("Jane", "Example", "http", "linkedin", str(tmp_path), "T0", "T1", "T2"):
        assert absent not in text


def test_summary_leaves_out_hidden_totals(standard: Path, tmp_path: Path) -> None:
    hidden = (
        "best-day",
        "daily-average",
        "engagement-rate",
        "followers",
        "monthly-engagements",
        "monthly-followers",
    )
    arguments = ["--summary", "--hide", "reached"]
    for block in hidden:
        arguments += ["--hide", block]
    assert run("linkedin-profile", standard, tmp_path, *arguments) == 0
    summary = json.loads((tmp_path / "linkedin-2026-dark.json").read_text())
    assert sorted(summary["totals"]) == ["engagements", "impressions"]
    assert all(sorted(bucket) == ["from", "impressions", "to"] for bucket in summary["buckets"])


def test_runs_are_byte_identical(build: Build, tmp_path: Path) -> None:
    export = build(NAMED)
    arguments = ["--summary", "--demographics", "--cpm", "9.99"]
    assert run("linkedin-profile", export, tmp_path / "a", *arguments) == 0
    assert run("linkedin-profile", export, tmp_path / "b", *arguments) == 0
    for name in ("linkedin-jane-example-2026-dark.gif", "linkedin-jane-example-2026-dark.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_skipped_blocks_are_reported(
    build: Build, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    export = build(sheets=frozenset({"ENGAGEMENT"}))
    assert run("linkedin-profile", export, tmp_path / "out") == 0
    assert capsys.readouterr().out.splitlines()[2:7] == [
        "skipped: followers (not in the export)",
        "skipped: monthly-followers (not in the export)",
        "skipped: name (not in the file name; pass --name to add one)",
        "skipped: reached (not in the export)",
        "skipped: top-posts (not in the export)",
    ]


def test_schema_describes_structure(
    standard: Path, build: Build, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("schema", standard) == 0
    out = capsys.readouterr().out
    assert 'sheet 2: "ENGAGEMENT"' in out
    assert 'row 1 (header): "Date" | "Impressions" | "Engagements"' in out
    assert "column 1: text x365" in out
    assert "parse: ok, schema version 1" in out
    assert "overview impressions total equals the daily sum: yes" in out
    assert "file name follows the pattern the name is read from: no" in out

    assert run("schema", build(NAMED)) == 0
    out = capsys.readouterr().out
    assert "file name shape: a_a a_9-9-9_9-9-9.a" in out
    assert "file name follows the pattern the name is read from: yes" in out
    assert "Jane" not in out


def test_schema_help_states_the_exception() -> None:
    help_text = " ".join(cli._parser().format_help().split())
    assert "schema" in help_text
    with pytest.raises(SystemExit):
        cli._parser().parse_args(["schema", "--help"])


def test_block_names_match() -> None:
    assert cli.BLOCKS == aggregate.BLOCKS
    assert list(cli.BLOCKS) == sorted(cli.BLOCKS)


def test_module_entry_point() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "year_wrap", "--version"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.returncode == 0
    assert done.stdout.startswith("year-wrap ")


def test_locale_comes_from_the_environment_or_the_option(
    standard: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def render(name: str, *arguments: str) -> tuple[bytes, str, str]:
        assert run("linkedin-profile", standard, tmp_path / name, "--summary", *arguments) == 0
        locale = json.loads((tmp_path / name / "linkedin-2026-dark.json").read_text())["locale"]
        return (
            (tmp_path / name / "linkedin-2026-dark.gif").read_bytes(),
            locale,
            capsys.readouterr().out,
        )

    english, code, out = render("english")
    assert code == "en"
    assert "locale: en" in out

    monkeypatch.setenv("LANG", "uk_UA.UTF-8")
    ukrainian, code, out = render("ukrainian")
    assert code == "uk"
    assert "locale: uk" in out
    assert ukrainian != english

    # The option wins over the environment, and gives the same file as the
    # environment does on its own.
    forced, code, _ = render("forced", "--locale", "en")
    assert code == "en"
    assert forced == english
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    chosen, _, _ = render("chosen", "--locale", "uk")
    assert chosen == ukrainian


def test_photo_and_description_are_drawn_when_given(
    standard: Path, photo_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain, full, hidden = tmp_path / "plain", tmp_path / "full", tmp_path / "hidden"
    assert run("linkedin-profile", standard, plain, "--summary") == 0
    given = ["--photo", photo_path, "--description", "Maintainer of things", "--summary"]
    assert run("linkedin-profile", standard, full, *given) == 0
    assert capsys.readouterr().err == ""
    assert (plain / "linkedin-2026-dark.gif").read_bytes() != (
        full / "linkedin-2026-dark.gif"
    ).read_bytes()

    text = (full / "linkedin-2026-dark.json").read_text()
    blocks = json.loads(text)["blocks"]
    assert "description" in blocks and "photo" in blocks
    assert not {"description", "photo"} & set(
        json.loads((plain / "linkedin-2026-dark.json").read_text())["blocks"]
    )
    # What the user supplies is drawn, not recorded.
    for absent in ("Maintainer", "photo.jpg", str(photo_path)):
        assert absent not in text

    assert (
        run(
            "linkedin-profile", standard, hidden, *given, "--hide", "photo", "--hide", "description"
        )
        == 0
    )
    assert (hidden / "linkedin-2026-dark.gif").read_bytes() == (
        plain / "linkedin-2026-dark.gif"
    ).read_bytes()


def test_unusable_photo_exits_1_and_writes_nothing(
    standard: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    junk = tmp_path / "photo.jpg"
    junk.write_text("SENTINEL-DATA not an image")
    for photo, message in (
        (junk, "error: photo: not a readable JPEG, PNG or WebP image\n"),
        (tmp_path / "missing.png", "error: photo: file not found or not readable\n"),
        (standard, "error: photo: not a readable JPEG, PNG or WebP image\n"),
    ):
        assert run("linkedin-profile", standard, out, "--photo", photo) == 1
        assert capsys.readouterr().err == message
        assert not out.exists()


def test_photo_url_is_downloaded_before_the_export_is_opened(
    standard: Path,
    photo_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from year_wrap import fetch
    from year_wrap.linkedin import reader

    order: list[str] = []
    read = reader.read

    def download(url: str) -> bytes:
        order.append(f"download {url}")
        return photo_path.read_bytes()

    def recorded_read(path: Path) -> reader.Export:
        order.append("read")
        return read(path)

    monkeypatch.setattr(fetch, "download", download)
    monkeypatch.setattr(reader, "read", recorded_read)

    url = "https://images.example/SENTINEL-DATA-photo.jpg"
    by_url, by_path = tmp_path / "url", tmp_path / "path"
    assert run("linkedin-profile", standard, by_url, "--photo", url) == 0
    assert order == [f"download {url}", "read"]
    out = capsys.readouterr().out
    assert out.startswith("fetched: photo, from the URL given (the only network request")
    assert "SENTINEL" not in out

    # The same photo from a file gives the same card, and downloads nothing.
    order.clear()
    assert run("linkedin-profile", standard, by_path, "--photo", photo_path) == 0
    assert order == ["read"]
    assert "fetched" not in capsys.readouterr().out
    assert (by_url / "linkedin-2026-dark.gif").read_bytes() == (
        by_path / "linkedin-2026-dark.gif"
    ).read_bytes()

    # A hidden photo is not downloaded.
    order.clear()
    assert (
        run("linkedin-profile", standard, tmp_path / "hidden", "--photo", url, "--hide", "photo")
        == 0
    )
    assert order == ["read"]


def test_failed_download_stops_before_the_export_is_opened(
    standard: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from year_wrap.linkedin import reader

    def never(path: Path) -> reader.Export:
        raise AssertionError("the export was opened")

    monkeypatch.setattr(reader, "read", never)
    out = tmp_path / "out"
    # The suite blocks sockets, so the download is stopped by the guard.
    url = "https://localhost:9/SENTINEL-DATA-photo.jpg"
    assert run("linkedin-profile", standard, out, "--photo", url) == 1
    captured = capsys.readouterr()
    assert captured.err == "error: a network operation was attempted and blocked\n"
    assert captured.out == ""
    assert not out.exists()

    assert run("linkedin-profile", standard, out, "--photo", "http://images.example/photo.jpg") == 2
    assert "https" in capsys.readouterr().err
    assert not out.exists()


def test_theme_option(standard: Path, tmp_path: Path) -> None:
    files = {}
    for name, arguments in (
        ("default", []),
        ("dark", ["--theme", "dark"]),
        ("light", ["--theme", "light"]),
    ):
        assert run("linkedin-profile", standard, tmp_path / name, "--summary", *arguments) == 0
        expected = "dark" if name == "default" else name
        # The theme is part of the file name, so both can share a directory.
        files[name] = (tmp_path / name / f"linkedin-2026-{expected}.gif").read_bytes()
        summary = (tmp_path / name / f"linkedin-2026-{expected}.json").read_text()
        assert json.loads(summary)["theme"] == expected
    assert files["default"] == files["dark"] != files["light"]
    assert cli.THEMES == tuple(sorted(__import__("year_wrap.render").render.THEMES))


def test_topics_are_drawn_when_given(
    standard: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain, full = tmp_path / "plain", tmp_path / "full"
    assert run("linkedin-profile", standard, plain) == 0
    topics = ["--topic", "Security", "--topic", "GRC", "--topic", "Open source", "--summary"]
    assert run("linkedin-profile", standard, full, *topics) == 0
    assert (plain / "linkedin-2026-dark.gif").read_bytes() != (
        full / "linkedin-2026-dark.gif"
    ).read_bytes()
    text = (full / "linkedin-2026-dark.json").read_text()
    assert "topics" in json.loads(text)["blocks"]
    # What the user types is drawn, not recorded.
    assert "Security" not in text and "GRC" not in text
    capsys.readouterr()

    out = tmp_path / "out"
    too_long: list[object] = []
    for number in range(6):
        too_long += ["--topic", f"A FAIRLY WIDE TOPIC NO {number}"]
    assert run("linkedin-profile", standard, out, *too_long) == 2
    assert not out.exists()
    assert "two lines" in capsys.readouterr().err


def test_files_are_named_after_the_year_and_the_theme(
    standard: Path,
    worst_case: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "shared"
    assert run("linkedin-profile", standard, out, "--theme", "light", "--summary") == 0
    assert run("linkedin-profile", standard, out, "--theme", "dark") == 0
    assert sorted(path.name for path in out.iterdir()) == [
        "linkedin-2026-dark.gif",
        "linkedin-2026-light.gif",
        "linkedin-2026-light.json",
    ]
    # The year is the one the period ends in, so another export or a shorter
    # period ending in the same year asks for --force.
    capsys.readouterr()
    assert run("linkedin-profile", worst_case, out) == 2
    assert "linkedin-2026-dark.gif" in capsys.readouterr().err
    assert run("linkedin-profile", standard, out, "--to", "2026-06-30", "--theme", "light") == 2
    assert "linkedin-2026-light.gif" in capsys.readouterr().err
    other = tmp_path / "other"
    assert run("linkedin-profile", worst_case, other, "--to", "2025-12-31") == 0
    assert [path.name for path in other.iterdir()] == ["linkedin-2025-dark.gif"]

    # With no directory given, the files go to output/ under the current one.
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    assert run("linkedin-profile", standard) == 0
    assert (tmp_path / "output" / "linkedin-2026-dark.gif").is_file()
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"wrote: {Path('output') / 'linkedin-2026-dark.gif'}"
    )
