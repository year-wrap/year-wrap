"""Draw the example cards shown on the site, from the synthetic test fixtures.

The site is a repository of its own, year-wrap/year-wrap.github.io. Pass the
path of its ``static/img``:

uv run python scripts/make_examples.py ../year-wrap.github.io/static/img

Every figure and name on them is made up by ``tests/make_fixtures.py``.
"""

import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from make_fixtures import FIXTURES, page_grids, save  # noqa: E402

from year_wrap.github import org_present, org_reader, repo_present, repo_reader  # noqa: E402
from year_wrap.github import present as github_present  # noqa: E402
from year_wrap.github import reader as github_reader  # noqa: E402
from year_wrap.linkedin import aggregate, page_present, page_reader, reader  # noqa: E402
from year_wrap.linkedin.present import present  # noqa: E402
from year_wrap.render import HEIGHT, PAGES, WIDTH, Card  # noqa: E402
from year_wrap.review import Review  # noqa: E402

# Each screen is drawn at this width, three side by side.
SCREEN = 540
THEMES = ("dark", "light")


def reviews(theme: str, scratch: Path) -> dict[str, Review]:
    """One review per kind of card, in ``theme``."""
    page = scratch / "page.xlsx"
    save(page_grids(), page)
    return {
        "github": github_present.build(
            github_reader.read(FIXTURES / "github.json"), github_present.Options(theme=theme)
        ),
        "linkedin": present(
            aggregate.build(
                reader.read(FIXTURES / "standard.xlsx"),
                aggregate.Options(
                    description="Writes about example things.",
                    name="Sample Person",
                    theme=theme,
                ),
            )
        ),
        "organization": org_present.build(
            org_reader.read(FIXTURES / "organization.json"), org_present.Options(theme=theme)
        ),
        "page": page_present.build(
            page_reader.read(page),
            page_present.Options(
                description="A sample page about example things.",
                name="Sample Page",
                theme=theme,
            ),
        ),
        "repository": repo_present.build(
            repo_reader.read(FIXTURES / "repository.json"), repo_present.Options(theme=theme)
        ),
    }


def main() -> None:
    """Write one picture of the three finished screens per card and theme."""
    if len(sys.argv) != 2:
        sys.exit("usage: make_examples.py DIRECTORY")
    target = Path(sys.argv[1])
    if not target.is_dir():
        sys.exit("error: not a directory")
    height = HEIGHT * SCREEN // WIDTH
    with tempfile.TemporaryDirectory() as scratch:
        for theme in THEMES:
            for name, review in reviews(theme, Path(scratch)).items():
                sheet = Image.new("RGB", (SCREEN * len(PAGES), height))
                for index, page in enumerate(PAGES):
                    frame = Card(review, page).frame().convert("RGB")
                    scaled = frame.resize((SCREEN, height), Image.Resampling.LANCZOS)
                    sheet.paste(scaled, (SCREEN * index, 0))
                sheet.save(target / f"{name}-{theme}.png", optimize=True)
                print(f"wrote: {name}-{theme}.png")


if __name__ == "__main__":
    main()
