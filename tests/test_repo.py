"""Requirements on the repository itself."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import make_fixtures

from year_wrap.linkedin import workbook

ROOT = Path(__file__).parent.parent
RUNTIME_DEPENDENCIES = {"defusedxml", "openpyxl", "pillow"}
SKIPPED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "dist",
    # Where the user keeps the files to draw from. Git ignores it.
    "input",
}
SPREADSHEETS = {".csv", ".ods", ".tsv", ".xls", ".xlsm", ".xlsx"}


def read(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def test_no_spreadsheet_outside_the_fixture_directory() -> None:
    found = set()
    for path in ROOT.rglob("*"):
        if SKIPPED_DIRECTORIES.intersection(path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in SPREADSHEETS:
            found.add(path.relative_to(ROOT).as_posix())
    assert found == {f"tests/fixtures/{name}" for name in make_fixtures.COMMITTED}


def test_fixtures_are_what_the_script_generates(tmp_path: Path) -> None:
    for name, spec in make_fixtures.COMMITTED.items():
        fresh = tmp_path / name
        make_fixtures.save(make_fixtures.grids(spec), fresh)
        assert workbook.load(make_fixtures.FIXTURES / name) == workbook.load(fresh), name


def test_json_fixtures_are_what_the_script_generates() -> None:
    for name, document in make_fixtures.COMMITTED_JSON.items():
        committed = json.loads((make_fixtures.FIXTURES / name).read_text(encoding="utf-8"))
        assert committed == document, name
    listed = sorted(path.name for path in make_fixtures.FIXTURES.glob("*.json"))
    assert listed == sorted(make_fixtures.COMMITTED_JSON)


def test_gitignore_blocks_real_exports() -> None:
    lines = read(".gitignore").splitlines()
    # Spreadsheets are ignored wherever they are, but for the fixtures, and so
    # is everything in the directory the user keeps input files in.
    for pattern in ("*.xls", "*.xlsx", "!tests/fixtures/*.xlsx", "input/*"):
        assert pattern in lines


def test_runtime_dependencies_match_the_allowlist() -> None:
    project = tomllib.loads(read("pyproject.toml"))["project"]
    declared = {}
    for requirement in project["dependencies"]:
        name, _, version = requirement.partition("==")
        assert version, f"{requirement} is not pinned"
        declared[name] = version
    assert set(declared) == RUNTIME_DEPENDENCIES

    locked = read("requirements.txt")
    for name, version in declared.items():
        assert f"{name}=={version} \\" in locked
    pins = [line for line in locked.splitlines() if "==" in line and not line.startswith(" ")]
    assert pins
    assert locked.count("--hash=sha256:") >= len(pins)


def test_readme_sections_and_statements() -> None:
    readme = read("README.md")
    for heading in (
        "## AI use",
        "## GitHub",
        "## How to verify the privacy claims",
        "## Install",
        "## Limitations",
        "## LinkedIn",
        "## What it does",
    ):
        assert heading in readme
    flat = " ".join(readme.split())
    assert "not affiliated with" in flat
    assert "uses no AI" in flat
    assert "written with AI assistance" in flat
    assert "--require-hashes" in flat


def test_project_name_avoids_trademarks() -> None:
    name = tomllib.loads(read("pyproject.toml"))["project"]["name"].casefold()
    assert "linkedin" not in name
    assert "wrapped" not in name


def test_licenses_are_present() -> None:
    assert read("LICENSE").startswith("MIT License")
    assert "SIL Open Font License" in read("src", "year_wrap", "fonts", "OFL.txt")
    assert "ISC License" in read("src", "year_wrap", "icons-LICENSE.txt")


def test_actions_and_hooks_are_pinned_to_commits() -> None:
    pinned = re.compile(r"[0-9a-f]{40} # \S")
    for workflow in ROOT.joinpath(".github", "workflows").glob("*.yml"):
        for used in re.findall(r"uses: (.+)", workflow.read_text(encoding="utf-8")):
            assert used.startswith("./") or pinned.match(used.partition("@")[2]), used
    revisions = re.findall(r"rev: (.+)", read(".pre-commit-config.yaml"))
    assert revisions and all(pinned.match(revision) for revision in revisions)


def test_hooks_use_the_versions_in_the_lock_file() -> None:
    locked = {
        package["name"]: package["version"] for package in tomllib.loads(read("uv.lock"))["package"]
    }
    config = read(".pre-commit-config.yaml")
    for name, repository in (("mypy", "mirrors-mypy"), ("ruff", "ruff-pre-commit")):
        found = re.search(rf"{repository}\n    rev: \S+ # v(\S+)", config)
        assert found and found[1] == locked[name], name
    pins = re.findall(r"- ([\w-]+)==(\S+)", config)
    assert pins
    for name, version in pins:
        assert version == locked[name], name


def test_ci_uses_no_secrets() -> None:
    for workflow in ROOT.joinpath(".github", "workflows").glob("*.yml"):
        assert "secrets." not in workflow.read_text(encoding="utf-8")


def test_skill_states_the_three_prohibitions() -> None:
    skill = " ".join(read("skill", "year-wrap", "SKILL.md").split())
    assert "Do not read the export." in skill
    assert "Do not read the JSON summary" in skill
    assert "Do not read the rendered images" in skill


def test_skill_script_emits_what_the_cli_emits(tmp_path: Path) -> None:
    script = ROOT / "skill" / "year-wrap" / "scripts" / "run.py"
    fixture = make_fixtures.FIXTURES / "standard.xlsx"
    out = tmp_path / "out"
    for arguments in (
        ["linkedin-profile", str(fixture), str(out), "--force", "--summary"],
        ["linkedin-profile", str(tmp_path / "missing.xlsx"), str(out)],
        ["schema", str(fixture)],
    ):
        results = [
            subprocess.run(
                [sys.executable, *launcher, *arguments],
                capture_output=True,
                check=False,
                text=True,
            )
            for launcher in (["-m", "year_wrap"], [str(script)])
        ]
        assert results[0].returncode == results[1].returncode
        assert results[0].stdout == results[1].stdout
        assert results[0].stderr == results[1].stderr
