"""The profile photo the user supplies."""

from pathlib import Path

import pytest
from conftest import make_photo
from PIL import Image

from year_wrap import photo
from year_wrap.errors import InputError

GROUND = (27, 31, 35)


def test_photo_is_turned_upright_cropped_and_scaled(photo_path: Path) -> None:
    loaded = photo.load(photo_path, GROUND)
    assert loaded.mode == "RGB"
    assert loaded.size == (photo.SIZE, photo.SIZE)
    # The fixture is marked as rotated, so its red ramp now runs sideways.
    left, right = loaded.getpixel((20, 280)), loaded.getpixel((540, 280))
    top, bottom = loaded.getpixel((280, 20)), loaded.getpixel((280, 540))
    assert isinstance(left, tuple) and isinstance(right, tuple)
    assert isinstance(top, tuple) and isinstance(bottom, tuple)
    assert abs(left[0] - right[0]) > 100
    assert abs(top[0] - bottom[0]) < 30


def test_no_metadata_is_carried_over(photo_path: Path) -> None:
    assert b"SENTINEL-DATA-EXIF" in photo_path.read_bytes()
    loaded = photo.load(photo_path, GROUND)
    assert not loaded.getexif()
    assert not loaded.info


def test_transparent_areas_take_the_ground_color(tmp_path: Path) -> None:
    path = tmp_path / "photo.png"
    Image.new("RGBA", (64, 64), (255, 0, 0, 0)).save(path)
    assert photo.load(path, GROUND).getpixel((100, 100)) == GROUND


@pytest.mark.parametrize("extension", ["png", "webp"])
def test_other_formats(tmp_path: Path, extension: str) -> None:
    path = tmp_path / f"photo.{extension}"
    make_photo().save(path)
    assert photo.load(path, GROUND).size == (photo.SIZE, photo.SIZE)


def test_formats_outside_the_list_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "photo.gif"
    make_photo().save(path)
    with pytest.raises(InputError, match="not a readable"):
        photo.load(path, GROUND)


def test_pixel_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "photo.png"
    make_photo().save(path)
    monkeypatch.setattr(photo, "MAX_PIXELS", 1000)
    with pytest.raises(InputError, match="40 million pixels"):
        photo.load(path, GROUND)


def test_size_cap(tmp_path: Path) -> None:
    path = tmp_path / "photo.jpg"
    with open(path, "wb") as stream:
        stream.truncate(photo.MAX_FILE_BYTES + 1)
    with pytest.raises(InputError, match="20 MB"):
        photo.load(path, GROUND)
