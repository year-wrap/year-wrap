"""Shared fixtures. The whole suite runs with the network guard installed."""

import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

from year_wrap import guard

sys.path.insert(0, str(Path(__file__).parent))

import make_fixtures

guard.install()

FIXTURES = Path(__file__).parent / "fixtures"

type Build = Callable[..., Path]


def make_photo() -> Image.Image:
    """A synthetic stand-in for a profile photo: gradients, no person."""
    red = Image.linear_gradient("L").resize((320, 400))
    green = Image.radial_gradient("L").resize((320, 400))
    blue = red.transpose(Image.Transpose.ROTATE_180)
    return Image.merge("RGB", (red, green, blue))


@pytest.fixture
def photo_path(tmp_path: Path) -> Path:
    """The synthetic photo as a JPEG file with EXIF metadata."""
    path = tmp_path / "input" / "photo.jpg"
    path.parent.mkdir(exist_ok=True)
    exif = Image.Exif()
    exif[0x010E] = "SENTINEL-DATA-EXIF"
    exif[0x0112] = 6
    make_photo().save(path, exif=exif, quality=90)
    return path


@pytest.fixture(autouse=True)
def fixed_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every test the same environment, whatever the machine is set to."""
    for variable in ("LC_ALL", "LC_NUMERIC"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("LANG", "en_US.UTF-8")


@pytest.fixture
def standard() -> Path:
    """The committed standard fixture: one calendar year, every sheet."""
    return FIXTURES / "standard.xlsx"


@pytest.fixture
def worst_case() -> Path:
    """The committed worst-case fixture: text dates and numbers, huge values."""
    return FIXTURES / "worst-case.xlsx"


@pytest.fixture
def build(tmp_path: Path) -> Build:
    """Write a generated export into the test's own directory."""

    def _build(name: str = "export.xlsx", **changes: object) -> Path:
        path = tmp_path / "input" / name
        path.parent.mkdir(exist_ok=True)
        spec = make_fixtures.Spec(**changes)  # type: ignore[arg-type]
        make_fixtures.save(make_fixtures.grids(spec), path)
        return path

    return _build


@pytest.fixture
def save_grids(tmp_path: Path) -> Callable[[dict[str, make_fixtures.Grid]], Path]:
    """Write hand-made grids as an export."""

    def _save(sheets: dict[str, make_fixtures.Grid]) -> Path:
        path = tmp_path / "input" / "export.xlsx"
        path.parent.mkdir(exist_ok=True)
        make_fixtures.save(sheets, path)
        return path

    return _save
