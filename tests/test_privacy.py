"""The privacy requirements. Each test fails if its requirement is broken."""

import ast
import os
import re
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from datetime import date
from importlib import resources
from pathlib import Path

import pytest
from _pytest.capture import CaptureResult
from make_fixtures import RECENT_POSTS_HEADER, Grid, Spec, grids

from year_wrap import cli, guard, render
from year_wrap.linkedin import aggregate, aliases
from year_wrap.values import parse_date

SOURCE = Path(__file__).parent.parent / "src" / "year_wrap"

# Every module the package may import. No networking, no subprocess.
ALLOWED_IMPORTS = frozenset(
    {
        "PIL",
        "argparse",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "importlib",
        "io",
        "itertools",
        "json",
        "math",
        "openpyxl",
        "os",
        "pathlib",
        "re",
        "string",
        "sys",
        "traceback",
        "typing",
        "warnings",
        "year_wrap",
        "zipfile",
    }
)
# Networking modules, allowed in one file only: the download of a photo URL.
NETWORK_IMPORTS = frozenset({"http", "urllib"})
# Ways to start another program or load code without an import statement.
FORBIDDEN_NAMES = frozenset(
    {"__import__", "eval", "exec", "execv", "fork", "import_module", "popen", "spawnv", "system"}
)
# The member's name is in the file name of the export. It may not be printed.
SENTINEL_FILE = "AggregateAnalytics_Sentinel Name_1987-03-01_1987-04-09.xlsx"
SENTINELS = ("1987", "90417", "SENTINEL-DATA", "Sentinel Name", "Sentinel")
STRUCTURE_SENTINELS = ("SENTINEL-HEADER", "SENTINEL-SHEET")

type Save = Callable[[dict[str, Grid]], Path]

_writes: list[tuple[str, str]] | None = None

_PATH_EVENTS = frozenset(
    {
        "os.chmod",
        "os.link",
        "os.mkdir",
        "os.remove",
        "os.rename",
        "os.rmdir",
        "os.symlink",
        "os.truncate",
        "os.utime",
        "shutil.copyfile",
        "shutil.move",
        "tempfile.mkdtemp",
        "tempfile.mkstemp",
    }
)
_WRITE_FLAGS = os.O_APPEND | os.O_CREAT | os.O_RDWR | os.O_TRUNC | os.O_WRONLY


def _audit(event: str, args: tuple[object, ...]) -> None:
    if _writes is None:
        return
    if event == "open":
        path, mode, flags = args
        if isinstance(mode, str):
            writing = any(letter in mode for letter in "+awx")
        else:
            writing = isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
        if writing:
            _writes.append((event, os.fsdecode(path) if isinstance(path, str | bytes) else "?"))
    elif event in _PATH_EVENTS:
        target = args[0] if args else None
        _writes.append((event, os.fsdecode(target) if isinstance(target, str | bytes) else "?"))


sys.addaudithook(_audit)


@pytest.fixture
def watched(
    tmp_path: Path, photo_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[Path, Path]]:
    """Record every write while the test runs, with throwaway home and temp.

    The photo fixture is requested here so that it is written before recording
    starts.
    """
    global _writes
    home, temp = tmp_path / "home", tmp_path / "temp"
    home.mkdir()
    temp.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    for name in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(name, str(temp))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    _writes = []
    try:
        yield home, temp
    finally:
        _writes = None


def sentinel_grids(date_style: str = "cell") -> dict[str, Grid]:
    """An export with a distinctive marker in every cell that holds data."""
    source = grids(Spec(date_style=date_style, days=40, start=date(1987, 3, 1)))
    urls: dict[str, str] = {}
    headers = {aliases.normalize(label) for label in RECENT_POSTS_HEADER}

    def mark(cell: object) -> object:
        if isinstance(cell, bool) or cell is None:
            return cell
        if isinstance(cell, int):
            return 904_170_000 + cell % 1000
        if isinstance(cell, float):
            return 0.090417
        if not isinstance(cell, str):
            return cell
        if cell.startswith("http"):
            return urls.setdefault(cell, f"https://sentinel.example/SENTINEL-DATA-URL-{len(urls)}")
        known = aliases.column_for(cell) or aliases.label_for(cell) or aliases.category_for(cell)
        if known or parse_date(cell) is not None or "1987" in cell:
            return cell
        if re.fullmatch(r"(< )?\d+%", cell) or aliases.normalize(cell) in headers:
            # Shares, and the headers of the sheet of recent posts.
            return cell
        if cell.startswith("Maximum of"):
            return cell
        return "SENTINEL-DATA-VALUE"

    marked = {
        title: [[mark(cell) for cell in row] for row in grid] for title, grid in source.items()
    }
    marked["ENGAGEMENT"][0].append("SENTINEL-HEADER")
    for row in marked["ENGAGEMENT"][1:]:
        row.append("SENTINEL-DATA-EXTRA")
    marked["CONTENT DEMOGRAPHICS"].append(
        ["SENTINEL-DATA-CATEGORY", "SENTINEL-DATA-VALUE", 0.090417]
    )
    marked["SENTINEL-SHEET"] = [
        ["SENTINEL-HEADER", "SENTINEL-HEADER"],
        ["SENTINEL-DATA-TEXT", "SENTINEL-DATA-TEXT"],
        ["SENTINEL-DATA-TEXT", "SENTINEL-DATA-TEXT", 904_170_001],
    ]
    return marked


def assert_quiet(captured: CaptureResult[str], *, structure: bool = False) -> None:
    # The values a run may print are in the name of an output file: the name
    # drawn on the card, and the year the period ends in.
    text = captured.out + captured.err
    for stem in ("linkedin-sentinel-name-1987-", "linkedin-1987-"):
        text = text.replace(stem, "linkedin-NAME-YEAR-")
    assert "sentinel" not in text.casefold() or structure
    for sentinel in SENTINELS + (() if structure else STRUCTURE_SENTINELS):
        assert sentinel not in text, sentinel


def save_named(sheets: dict[str, Grid], save_grids: Save) -> Path:
    path = save_grids(sheets)
    return path.rename(path.with_name(SENTINEL_FILE))


def test_sockets_are_blocked_for_the_whole_suite() -> None:
    with pytest.raises(guard.NetworkBlockedError):
        socket.socket()
    with pytest.raises(guard.NetworkBlockedError):
        socket.getaddrinfo("localhost", 80)


def test_cli_installs_the_guard_itself() -> None:
    code = (
        "import socket\n"
        "from year_wrap.cli import main\n"
        "main(['--version'])\n"
        "for attempt in (socket.socket, lambda: socket.getaddrinfo('localhost', 80)):\n"
        "    try:\n"
        "        attempt()\n"
        "    except BaseException as error:\n"
        "        print(type(error).__name__)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, check=False, text=True)
    assert done.stdout.splitlines()[1:] == ["NetworkBlockedError", "NetworkBlockedError"]


def test_sockets_are_blocked_between_the_download_and_the_export() -> None:
    # In a fresh process: the guard is off while the photo is downloaded, and
    # on before the export is read. The download itself is replaced, so this
    # test makes no request.
    code = (
        "import sys\n"
        "from year_wrap import cli, fetch, guard\n"
        "from year_wrap.linkedin import reader\n"
        "from year_wrap.errors import InputError\n"
        "def download(url):\n"
        "    print('download', guard._installed)\n"
        "    return b''\n"
        "def read(path):\n"
        "    print('read', guard._installed)\n"
        "    raise InputError('stop here')\n"
        "fetch.download = download\n"
        "reader.read = read\n"
        "cli.main(['linkedin-profile', 'export.xlsx', sys.argv[1], '--photo', 'https://images.example/p.jpg'])\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, "unused-output-directory"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.stdout.splitlines()[:3] == [
        "download False",
        "fetched: photo, from the URL given (the only network request of this run)",
        "read True",
    ]


def test_networking_code_is_loaded_only_for_a_photo_url(standard: Path, tmp_path: Path) -> None:
    code = (
        "import sys\n"
        "from year_wrap import cli\n"
        "status = cli.main(sys.argv[1:])\n"
        "print(status, 'year_wrap.fetch' in sys.modules, 'urllib.request' in sys.modules)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, "linkedin-profile", str(standard), str(tmp_path / "out")],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.stdout.splitlines()[-1] == "0 False False"


def test_guard_cannot_be_swallowed_as_an_ordinary_error() -> None:
    assert not issubclass(guard.NetworkBlockedError, Exception)


def test_package_imports_only_allowed_modules() -> None:
    files = sorted(SOURCE.rglob("*.py"))
    assert files
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [(node.module or "").split(".")[0]]
            elif isinstance(node, ast.Name | ast.Attribute):
                name = node.id if isinstance(node, ast.Name) else node.attr
                assert name not in FORBIDDEN_NAMES, f"{file.name}: {name}"
                continue
            else:
                continue
            allowed = ALLOWED_IMPORTS | (NETWORK_IMPORTS if file.name == "fetch.py" else set())
            for root in roots:
                assert root in allowed, f"{file.name}: {root}"


def test_only_the_cli_reaches_the_download_and_only_inside_a_function() -> None:
    for file in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        nested = {
            id(node)
            for function in ast.walk(tree)
            if isinstance(function, ast.FunctionDef)
            for node in ast.walk(function)
        }
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom) and node.module == "year_wrap":
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.Import):
                names = [alias.name.removeprefix("year_wrap.") for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module == "year_wrap.fetch":
                names = ["fetch"]
            if "fetch" in names:
                assert file.name == "cli.py", file.name
                assert id(node) in nested, "imported at the top of the module"


def test_no_url_literal_in_runtime_source() -> None:
    # One address is allowed, once: the one written in the footer of the card.
    # It is drawn as text and never requested.
    footer = f'SITE = "{render.SITE}"'.casefold()
    for file in sorted(SOURCE.rglob("*.py")):
        text = file.read_text(encoding="utf-8").casefold()
        assert text.count(footer) == (1 if file.name == "render.py" else 0), file.name
        text = text.replace(footer, "")
        for marker in ("ftp:", "http:", "https:", "www."):
            assert marker not in text, f"{file.name}: {marker}"


def test_font_ships_inside_the_package() -> None:
    fonts = resources.files("year_wrap").joinpath("fonts")
    assert fonts.joinpath("Inter.ttf").read_bytes()[:4] == b"\x00\x01\x00\x00"
    assert "SIL Open Font License" in fonts.joinpath("OFL.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        [
            "--cpm",
            "12.5",
            "--currency",
            "EUR",
            "--demographics",
            "--force",
            "--hide",
            "best-day",
            "--name",
            "Jane Doe",
            "--summary",
            "--theme",
            "light",
        ],
        ["--from", "2026-03-01", "--to", "2026-04-15", "--summary"],
        ["--year", "2026"],
    ],
)
def test_writes_stay_in_the_output_directory(
    arguments: list[str],
    standard: Path,
    photo_path: Path,
    tmp_path: Path,
    watched: tuple[Path, Path],
) -> None:
    home, temp = watched
    out = tmp_path / "out"
    given = [*arguments, "--photo", str(photo_path), "--description", "Maintainer of things"]
    assert cli.main(["linkedin-profile", str(standard), str(out), *given]) == 0
    assert cli.main(["schema", str(standard)]) == 0
    assert cli.main(["linkedin-profile", str(tmp_path / "missing.xlsx"), str(out), "--force"]) == 1

    assert _writes
    for event, path in _writes:
        assert Path(path).resolve().is_relative_to(out.resolve()), (event, path)
    assert list(home.iterdir()) == []
    assert list(temp.iterdir()) == []
    assert sys.dont_write_bytecode is True


@pytest.mark.parametrize("date_style", ["cell", "mdy"])
def test_success_paths_print_no_value(
    date_style: str,
    save_grids: Save,
    photo_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    export = save_named(sentinel_grids(date_style), save_grids)
    out = tmp_path / "out"
    # The photo carries a marker in its metadata, and the description is one.
    options = ["--demographics", "--summary", "--cpm", "5", "--photo", str(photo_path)]
    options += ["--description", "SENTINEL-DATA-DESCRIPTION"]
    assert cli.main(["linkedin-profile", str(export), str(out), *options]) == 0
    assert_quiet(capsys.readouterr())
    # The name, the description and the photo are drawn on the card. None is
    # written as text into any file, and no metadata of the photo is copied.
    for written in out.iterdir():
        assert b"SENTINEL" not in written.read_bytes().upper(), written.name
    narrowed = ["--from", "1987-03-05", "--to", "1987-03-20", "--force", "--demographics"]
    assert cli.main(["linkedin-profile", str(export), str(out), *narrowed]) == 0
    captured = capsys.readouterr()
    assert "skipped: reached" in captured.out
    assert_quiet(captured)


def test_total_mismatch_warning_prints_no_value(
    save_grids: Save, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Marking the cells breaks the stated total, so the warning path runs.
    export = save_named(sentinel_grids(), save_grids)
    assert cli.main(["linkedin-profile", str(export), str(tmp_path / "out")]) == 0
    captured = capsys.readouterr()
    assert captured.err.startswith("warning: the impressions total")
    assert_quiet(captured)


def test_schema_prints_structure_but_no_data(
    save_grids: Save, capsys: pytest.CaptureFixture[str]
) -> None:
    for date_style in ("cell", "mdy"):
        export = save_named(sentinel_grids(date_style), save_grids)
        assert cli.main(["schema", str(export)]) == 0
        captured = capsys.readouterr()
        # Header labels and sheet names are the stated exception.
        assert "SENTINEL-HEADER" in captured.out
        assert_quiet(captured, structure=True)


BAD_CELLS = [
    ("CONTENT DEMOGRAPHICS", 2, 1, 904_170_001, "demographics.value: unreadable value at row 3"),
    (
        "CONTENT DEMOGRAPHICS",
        2,
        2,
        "SENTINEL-DATA-BAD",
        "demographics.share: unreadable value at row 3",
    ),
    ("ENGAGEMENT", 5, 0, "SENTINEL-DATA-BAD", "daily.date: unreadable value at row 6"),
    ("ENGAGEMENT", 5, 1, "SENTINEL-DATA-BAD", "daily.impressions: unreadable value at row 6"),
    ("ENGAGEMENT", 5, 2, "SENTINEL-DATA-BAD", "daily.engagements: unreadable value at row 6"),
    ("FOLLOWERS", 5, 0, "SENTINEL-DATA-BAD", "followers.date: unreadable value at row 6"),
    ("FOLLOWERS", 5, 1, "SENTINEL-DATA-BAD", "followers.new_followers: unreadable value at row 6"),
    ("TOP POSTS", 4, 0, 904_170_001, "top_posts.post_url: unreadable value at row 5"),
    ("TOP POSTS", 4, 1, "SENTINEL-DATA-BAD", "top_posts.publish_date: unreadable value at row 5"),
    ("TOP POSTS", 4, 2, "SENTINEL-DATA-BAD", "top_posts.engagements: unreadable value at row 5"),
    ("TOP POSTS", 4, 6, "SENTINEL-DATA-BAD", "top_posts.impressions: unreadable value at row 5"),
]


@pytest.mark.parametrize(("sheet", "row", "column", "value", "message"), BAD_CELLS)
def test_errors_point_and_do_not_quote(
    sheet: str,
    row: int,
    column: int,
    value: object,
    message: str,
    save_grids: Save,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sheets = sentinel_grids()
    sheets[sheet][row][column] = value
    export = save_named(sheets, save_grids)
    out = tmp_path / "out"
    assert cli.main(["linkedin-profile", str(export), str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.err == f"error: {message}\n"
    assert_quiet(captured)
    assert not out.exists()

    assert cli.main(["schema", str(export)]) == 0
    captured = capsys.readouterr()
    assert f"parse: failed: {message}" in captured.out
    assert_quiet(captured, structure=True)


def test_other_failures_print_no_value(
    save_grids: Save,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "out"

    # Not a workbook at all.
    junk = tmp_path / SENTINEL_FILE
    junk.write_text("SENTINEL-DATA 90417 1987")
    for command in (["linkedin-profile", str(junk), str(out)], ["schema", str(junk)]):
        assert cli.main(command) == 1
        assert_quiet(capsys.readouterr())

    # A workbook in another layout.
    sheets = sentinel_grids()
    del sheets["ENGAGEMENT"]
    export = save_named(sheets, save_grids)
    assert cli.main(["linkedin-profile", str(export), str(out)]) == 1
    assert_quiet(capsys.readouterr())

    # Dates that are ambiguous, and days that are missing.
    header: list[object] = ["Date", "Impressions", "Engagements"]
    for rows in (
        [["1/2/1987", 904_170_001, 904_170_002]],
        [[date(1987, 1, day), 904_170_001, 904_170_002] for day in (1, 2, 5)],
    ):
        export = save_named({"ENGAGEMENT": [header, *rows]}, save_grids)
        assert cli.main(["linkedin-profile", str(export), str(out)]) == 1
        assert_quiet(capsys.readouterr())

    # Usage errors that depend on the data.
    export = save_named(sentinel_grids(), save_grids)
    assert cli.main(["linkedin-profile", str(export), str(out), "--year", "2026"]) == 2
    assert_quiet(capsys.readouterr())
    assert not out.exists()

    # An unexpected exception: its type and location are printed, not its message.
    def explode(*_: object) -> None:
        raise ValueError("SENTINEL-DATA 90417 1987")

    monkeypatch.setattr(aggregate, "build", explode)
    assert cli.main(["linkedin-profile", str(export), str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("error: internal error (ValueError at test_privacy.py:")
    assert_quiet(captured)
    assert not out.exists()
