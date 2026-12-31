"""Command line interface.

Standard output and standard error carry only fixed status phrases, output
paths, option names and the tool's own names for sheets and columns. The
``schema`` command is the one stated exception: it also prints header labels.
"""

import argparse
import os
import re
import sys
import traceback
import warnings
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING

from year_wrap import __version__, guard
from year_wrap.errors import InputError, UsageError

if TYPE_CHECKING:
    from year_wrap.review import Review

# Kept in step with year_wrap.aggregate.BLOCKS, which is imported only after
# start-up settings are applied.
BLOCKS = (
    "ad-value",
    "best-day",
    "daily-average",
    "demographics",
    "description",
    "engagement-rate",
    "engagements",
    "followers",
    "impressions",
    "monthly-engagements",
    "monthly-followers",
    "monthly-impressions",
    "name",
    "period",
    "photo",
    "reached",
    "top-posts",
    "topics",
    "weekday-impressions",
)
# Kept in step with year_wrap.github.present.BLOCKS, for the same reason.
GITHUB_BLOCKS = (
    "active-days",
    "best-day",
    "commits",
    "contributions",
    "description",
    "issues",
    "languages",
    "monthly-contributions",
    "name",
    "period",
    "photo",
    "private",
    "pull-requests",
    "pull-requests-merged",
    "repositories",
    "repositories-created",
    "reviews",
    "streak",
    "top-repositories",
    "topics",
    "weekday-contributions",
    "workplace",
)
# Kept in step with year_wrap.github.repo_present.BLOCKS, for the same reason.
REPOSITORY_BLOCKS = (
    "active-days",
    "best-day",
    "commits",
    "contributors",
    "contributors-growth",
    "description",
    "forks",
    "issues",
    "languages",
    "lines",
    "monthly-commits",
    "monthly-forks",
    "name",
    "period",
    "photo",
    "previous-year",
    "pull-requests",
    "releases",
    "stars",
    "stars-growth",
    "top-contributors",
    "weekday-commits",
)
# Kept in step with year_wrap.linkedin.page_present.BLOCKS, for the same reason.
PAGE_BLOCKS = (
    "best-day",
    "clicks",
    "comments",
    "daily-average",
    "description",
    "engagement-rate",
    "impressions",
    "monthly-engagements",
    "monthly-impressions",
    "name",
    "period",
    "photo",
    "posts",
    "reactions",
    "reposts",
    "top-posts",
    "weekday-impressions",
)
DEFAULT_OUTPUT = "output"
EXIT_INPUT = 1
# Kept in step with year_wrap.render.THEMES, for the same reason.
THEMES = ("dark", "light")
# Kept in step with year_wrap.text.LOCALES, for the same reason.
LOCALES = ("de", "en", "es", "fr", "pl", "uk")
EXIT_OK = 0
EXIT_USAGE = 2
MAX_CPM = Decimal(100_000)
MAX_DESCRIPTION_LENGTH = 160
MAX_NAME_LENGTH = 80
# The most a name takes of a file name.
MAX_SLUG_LENGTH = 60
MAX_TOPIC_LENGTH = 24
MAX_TOPICS = 6
# A photo given with a scheme is a URL; anything else is a file path.
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return its exit code."""
    # Nothing is cached next to the installed code during this run.
    sys.dont_write_bytecode = True
    warnings.simplefilter("ignore")
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="backslashreplace")

    try:
        try:
            arguments = _parser().parse_args(argv)
            downloaded = _download_photo(arguments)
        finally:
            # From here on no dependency can open a socket. The one request the
            # tool can make, for a photo given as a URL, is already over, and
            # the export has not been opened yet.
            guard.install()
        if arguments.command == "schema":
            return _schema(arguments)
        if arguments.command == "github-script":
            return _github_script()
        if arguments.command == "github-profile":
            return _github(arguments, downloaded)
        if arguments.command == "linkedin-page":
            return _page(arguments, downloaded)
        if arguments.command == "github-repository":
            return _repository(arguments, downloaded)
        return _render(arguments, downloaded)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_INPUT
    except guard.NetworkBlockedError:
        print("error: a network operation was attempted and blocked", file=sys.stderr)
        return EXIT_INPUT
    except Exception as error:
        # The message of an unexpected exception may quote the export, so only
        # its type and the place it was raised are printed.
        frames = traceback.extract_tb(error.__traceback__)
        where = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
        print(f"error: internal error ({type(error).__name__} at {where})", file=sys.stderr)
        return EXIT_INPUT


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Make a year-in-review card from your own LinkedIn or GitHub data: a "
            "profile or a page on LinkedIn, a profile or a repository on GitHub. "
            "Runs offline and keeps nothing."
        ),
        prog="year-wrap",
    )
    parser.add_argument("--version", action="version", version=f"year-wrap {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    render = commands.add_parser(
        "linkedin-profile",
        description=(
            "Write one animation in three screens to the output directory, named after "
            "the platform, the name on the card, the year and the theme "
            "(linkedin-jane-example-2026-dark.gif). "
            "The first shows your photo, name, description and the count of impressions. "
            "The second shows how impressions added up over the period, with new "
            "followers, engagements and members reached. The third shows impressions by "
            "month and by weekday and lists the top posts. "
            "The figures and the name come from the export and its file name; a photo "
            "and a description are drawn only if you pass them. Prints status and "
            "output paths only. The paths hold the name on the card and the year; "
            "no other value from the export is printed."
        ),
        help="write the animation",
    )
    render.add_argument("export", help="path to the XLSX export downloaded from LinkedIn")
    render.add_argument(
        "output_dir",
        default=DEFAULT_OUTPUT,
        help="directory to write to, created if missing (default: output)",
        nargs="?",
    )
    render.add_argument(
        "--cpm",
        help=(
            "cost per 1,000 impressions; turns on the ad-equivalent value, which is "
            "drawn with this rate and marked as an estimate"
        ),
        metavar="RATE",
        type=_cpm,
    )
    render.add_argument(
        "--currency",
        default="USD",
        help="three-letter currency code for --cpm (default: USD)",
        metavar="CODE",
        type=_currency,
    )
    render.add_argument(
        "--demographics", action="store_true", help="draw the audience demographics block"
    )
    render.add_argument(
        "--description",
        help=(
            "a line about you to draw under your name, such as your headline; up to "
            "160 characters. It is typed here: the export holds none, and the tool "
            "never contacts LinkedIn"
        ),
        metavar="TEXT",
        type=_description,
    )
    render.add_argument(
        "--force", action="store_true", help="overwrite output files that already exist"
    )
    render.add_argument(
        "--from",
        dest="period_from",
        help="first day of the period (default: first day of the export)",
        metavar="YYYY-MM-DD",
        type=_day,
    )
    render.add_argument(
        "--hide",
        action="append",
        choices=BLOCKS,
        default=[],
        help="leave a block off the card; may be repeated",
        metavar="BLOCK",
    )
    render.add_argument(
        "--locale",
        choices=LOCALES,
        help=(
            "locale for number formats (default: the locale of your "
            "system, else en). Dates and words on the card stay in English"
        ),
        metavar="CODE",
    )
    render.add_argument(
        "--name",
        help=(
            "display name to draw instead of the one LinkedIn put in the file name of the export"
        ),
        metavar="TEXT",
        type=_name,
    )
    render.add_argument(
        "--photo",
        help=(
            "a profile photo of yours (JPEG, PNG or WebP) to draw above your name: a "
            "file path, or an https URL. Only its pixels are used. A URL makes the "
            "tool's one network request: it is sent before the export is opened and "
            "carries only that URL to the host it names"
        ),
        metavar="PATH_OR_URL",
    )
    render.add_argument(
        "--summary",
        action="store_true",
        help="also write the totals as JSON, next to the animation and named like it",
    )
    render.add_argument(
        "--theme",
        choices=THEMES,
        default="dark",
        help=(
            "colors of the card: dark or light, to match the LinkedIn mode it will "
            "be seen in (default: dark)"
        ),
    )
    render.add_argument(
        "--to",
        dest="period_to",
        help="last day of the period (default: last day of the export)",
        metavar="YYYY-MM-DD",
        type=_day,
    )
    render.add_argument(
        "--topic",
        action="append",
        default=[],
        help=(
            "a main topic of yours to draw on the second screen, up to 24 "
            "characters; may be repeated up to 6 times. Topics are typed here: the "
            "export has no post text to take them from"
        ),
        metavar="TEXT",
        type=_topic,
    )
    render.add_argument(
        "--year",
        help="draw one calendar year; cannot be combined with --from or --to",
        metavar="YYYY",
        type=_year,
    )
    render.epilog = "Blocks: " + ", ".join(BLOCKS) + ". Locales: " + ", ".join(LOCALES) + "."

    github = commands.add_parser(
        "github-profile",
        description=(
            "Write one animation in three screens to the output directory, named after "
            "the platform, the name on the card, the year and the theme "
            "(github-jane-example-2026-dark.gif), from a contributions file "
            "you saved with the gh command. The first screen shows your photo, name, "
            "bio and the count of contributions. The second shows how they added up "
            "over the period, with commits, pull requests, issues and reviews, "
            "and your top languages. The third breaks them down by month and by weekday "
            "and lists your top public repositories. "
            "The tool does not call GitHub: it reads the file. Prints status and output "
            "paths only. The paths hold the name on the card and the year; no other "
            "value from the file is printed."
        ),
        help="write the animation for GitHub contributions",
    )
    github.add_argument(
        "export", help="path to the JSON file saved with the gh command in the README"
    )
    github.add_argument(
        "output_dir",
        default=DEFAULT_OUTPUT,
        help="directory to write to, created if missing (default: output)",
        nargs="?",
    )
    github.add_argument(
        "--description",
        help="a line about you to draw under your name, in place of the bio in the file",
        metavar="TEXT",
        type=_description,
    )
    github.add_argument(
        "--force", action="store_true", help="overwrite output files that already exist"
    )
    github.add_argument(
        "--hide",
        action="append",
        choices=GITHUB_BLOCKS,
        default=[],
        help="leave a block off the card; may be repeated",
        metavar="BLOCK",
    )
    github.add_argument(
        "--locale",
        choices=LOCALES,
        help=(
            "locale for number formats (default: the locale of your "
            "system, else en). Dates and words on the card stay in English"
        ),
        metavar="CODE",
    )
    github.add_argument(
        "--name",
        help="display name to draw in place of the name in the file",
        metavar="TEXT",
        type=_name,
    )
    github.add_argument(
        "--photo",
        help=(
            "a profile photo of yours (JPEG, PNG or WebP) to draw above your name: a "
            "file path, or an https URL such as your avatar's. A URL makes the tool's "
            "one network request: it is sent before the file is opened and carries "
            "only that URL to the host it names"
        ),
        metavar="PATH_OR_URL",
    )
    github.add_argument(
        "--summary",
        action="store_true",
        help="also write the totals as JSON, next to the animation and named like it",
    )
    github.add_argument(
        "--theme",
        choices=THEMES,
        default="dark",
        help="colors of the card: dark or light (default: dark)",
    )
    github.add_argument(
        "--topic",
        action="append",
        default=[],
        help=(
            "a main topic of yours to draw on the second screen, up to 24 "
            "characters; may be repeated up to 6 times"
        ),
        metavar="TEXT",
        type=_topic,
    )
    github.epilog = "Blocks: " + ", ".join(GITHUB_BLOCKS) + ". Locales: " + ", ".join(LOCALES) + "."

    repository = commands.add_parser(
        "github-repository",
        description=(
            "Write one animation in three screens to the output directory, named after "
            "the platform, the name on the card, the year and the theme "
            "(github-owner-name-2026-dark.gif), from a repository file "
            "you saved with the gh commands. The first screen shows the name of the "
            "repository, its description and the count of commits. The second shows how "
            "they added up over the period, counts contributors, active days and lines "
            "added, and breaks commits down by month and by weekday. The third shows "
            "pull requests merged, issues closed, releases, new stars and new forks, "
            "the growth of stars and contributors, new forks per month and the "
            "languages of the code. "
            "The tool does not call GitHub: it reads the file. Prints status and output "
            "paths only. The paths hold the name on the card and the year; no other "
            "value from the file is printed."
        ),
        help="write the animation for one GitHub repository",
    )
    repository.add_argument(
        "export", help="path to the JSON file saved with the gh commands in the README"
    )
    repository.add_argument(
        "output_dir",
        default=DEFAULT_OUTPUT,
        help="directory to write to, created if missing (default: output)",
        nargs="?",
    )
    repository.add_argument(
        "--contributors",
        action="store_true",
        help=(
            "name the five accounts with the most commits. Off by default: it puts "
            "other people on the card"
        ),
    )
    repository.add_argument(
        "--description",
        help="a line to draw under the name, in place of the description in the file",
        metavar="TEXT",
        type=_description,
    )
    repository.add_argument(
        "--force", action="store_true", help="overwrite output files that already exist"
    )
    repository.add_argument(
        "--hide",
        action="append",
        choices=REPOSITORY_BLOCKS,
        default=[],
        help="leave a block off the card; may be repeated",
        metavar="BLOCK",
    )
    repository.add_argument(
        "--locale",
        choices=LOCALES,
        help=(
            "locale for number formats (default: the locale of your "
            "system, else en). Dates and words on the card stay in English"
        ),
        metavar="CODE",
    )
    repository.add_argument(
        "--name",
        help="name to draw in place of the owner and name in the file",
        metavar="TEXT",
        type=_name,
    )
    repository.add_argument(
        "--photo",
        help=(
            "a picture (JPEG, PNG or WebP) to draw above the name, such as the avatar "
            "of the owner: a file path, or an https URL. A URL makes the tool's one "
            "network request: it is sent before the file is opened and carries only "
            "that URL to the host it names"
        ),
        metavar="PATH_OR_URL",
    )
    repository.add_argument(
        "--summary",
        action="store_true",
        help="also write the totals as JSON, next to the animation and named like it",
    )
    repository.add_argument(
        "--theme",
        choices=THEMES,
        default="dark",
        help="colors of the card: dark or light (default: dark)",
    )
    repository.epilog = (
        "Blocks: " + ", ".join(REPOSITORY_BLOCKS) + ". Locales: " + ", ".join(LOCALES) + "."
    )

    page = commands.add_parser(
        "linkedin-page",
        description=(
            "Write one animation in three screens to the output directory, named after "
            "the platform, the name on the card, the year and the theme "
            "(linkedin-sample-page-2026-dark.gif), from the content export of a "
            "LinkedIn page you administer. The first screen shows the name you pass and "
            "the count of impressions. The second shows how they added up over the "
            "period, with reactions, comments, reposts, clicks and engagements per "
            "month. The third shows the engagement rate, impressions by month and by "
            "weekday and the top posts, by their dates only. "
            "The tool never contacts LinkedIn. Prints status and output paths only. "
            "The paths hold the name on the card and the year; no other value from "
            "the export is printed."
        ),
        help="write the animation for a LinkedIn page",
    )
    page.add_argument("export", help="path to the content export of the page, saved as XLSX")
    page.add_argument(
        "output_dir",
        default=DEFAULT_OUTPUT,
        help="directory to write to, created if missing (default: output)",
        nargs="?",
    )
    page.add_argument(
        "--description",
        help="a line about the page to draw under its name; up to 160 characters",
        metavar="TEXT",
        type=_description,
    )
    page.add_argument(
        "--force", action="store_true", help="overwrite output files that already exist"
    )
    page.add_argument(
        "--hide",
        action="append",
        choices=PAGE_BLOCKS,
        default=[],
        help="leave a block off the card; may be repeated",
        metavar="BLOCK",
    )
    page.add_argument(
        "--locale",
        choices=LOCALES,
        help=(
            "locale for number formats (default: the locale of your "
            "system, else en). Dates and words on the card stay in English"
        ),
        metavar="CODE",
    )
    page.add_argument(
        "--name",
        help="the name of the page to draw; the export does not hold it",
        metavar="TEXT",
        type=_name,
    )
    page.add_argument(
        "--photo",
        help=(
            "a picture (JPEG, PNG or WebP) to draw above the name, such as the logo of "
            "the page: a file path, or an https URL. A URL makes the tool's one network "
            "request: it is sent before the export is opened and carries only that URL "
            "to the host it names"
        ),
        metavar="PATH_OR_URL",
    )
    page.add_argument(
        "--summary",
        action="store_true",
        help="also write the totals as JSON, next to the animation and named like it",
    )
    page.add_argument(
        "--theme",
        choices=THEMES,
        default="dark",
        help="colors of the card: dark or light (default: dark)",
    )
    page.epilog = "Blocks: " + ", ".join(PAGE_BLOCKS) + ". Locales: " + ", ".join(LOCALES) + "."

    commands.add_parser(
        "github-script",
        description=(
            "Print the shell script that saves the GitHub data for a card, using the "
            "GitHub CLI. year-wrap itself makes no request: pipe the script to sh, as in "
            "'year-wrap github-script | sh -s -- profile 2026' or "
            "'year-wrap github-script | sh -s -- repository OWNER/NAME 2026', or save it "
            "and read it first."
        ),
        help="print the script that saves the GitHub data for a card",
    )

    schema = commands.add_parser(
        "schema",
        description=(
            "Print the structure of an export for format-drift bug reports: sheet "
            "names, header labels, column types, row counts and the shapes of text "
            "cells. This is the one command that prints text read from the file "
            "(header labels and the labels of label and value pairs, with digits "
            "masked). It prints no data cell values. "
            "Read the output before sharing it."
        ),
        help="print the structure of an export, without its data",
    )
    schema.add_argument("export", help="path to the XLSX export downloaded from LinkedIn")
    return parser


def _cpm(text: str) -> Decimal:
    try:
        rate = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("expected a number") from None
    if not rate.is_finite() or not 0 < rate <= MAX_CPM:
        raise argparse.ArgumentTypeError("expected a rate above 0 and at most 100000")
    return rate


def _currency(text: str) -> str:
    if not re.fullmatch(r"[A-Z]{3}", text):
        raise argparse.ArgumentTypeError("expected three capital letters, such as USD")
    return text


def _day(text: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise argparse.ArgumentTypeError("expected a date as YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a date as YYYY-MM-DD") from None


def _description(text: str) -> str:
    description = " ".join(text.split())
    if (
        not description
        or len(description) > MAX_DESCRIPTION_LENGTH
        or not description.isprintable()
    ):
        raise argparse.ArgumentTypeError("expected 1 to 160 printable characters")
    return description


def _topic(text: str) -> str:
    topic = " ".join(text.split())
    if not topic or len(topic) > MAX_TOPIC_LENGTH or not topic.isprintable():
        raise argparse.ArgumentTypeError("expected 1 to 24 printable characters")
    return topic


def _name(text: str) -> str:
    name = " ".join(text.split())
    if not name or len(name) > MAX_NAME_LENGTH or not name.isprintable():
        raise argparse.ArgumentTypeError("expected 1 to 80 printable characters")
    return name


def _year(text: str) -> int:
    if not re.fullmatch(r"\d{4}", text) or not 2000 <= int(text) <= 2100:
        raise argparse.ArgumentTypeError("expected a year between 2000 and 2100")
    return int(text)


def _download_photo(arguments: argparse.Namespace) -> bytes | None:
    """Download the photo when it was given as a URL. Runs before the guard."""
    photo = getattr(arguments, "photo", None)
    if photo is None or "photo" in arguments.hide or not _URL.match(photo):
        return None
    # Imported only here: a run without a photo URL loads no networking code.
    from year_wrap import fetch

    data = fetch.download(photo)
    print("fetched: photo, from the URL given (the only network request of this run)")
    return data


def _github_script() -> int:
    from importlib import resources

    script = resources.files("year_wrap").joinpath("github", "github-data.sh").read_bytes()
    # As bytes: a shell does not read the line endings Windows would write.
    sys.stdout.flush()
    sys.stdout.buffer.write(script)
    sys.stdout.buffer.flush()
    return EXIT_OK


def _schema(arguments: argparse.Namespace) -> int:
    from year_wrap.linkedin import describe

    for line in describe.describe(Path(arguments.export)):
        print(line)
    return EXIT_OK


def _render(arguments: argparse.Namespace, downloaded: bytes | None) -> int:
    from year_wrap.linkedin import aggregate, reader
    from year_wrap.linkedin.present import present
    from year_wrap.text import detect

    if arguments.year is not None and (arguments.period_from or arguments.period_to):
        raise UsageError("--year cannot be combined with --from or --to")
    if len(arguments.topic) > MAX_TOPICS:
        raise UsageError(f"at most {MAX_TOPICS} topics can be drawn")

    directory = Path(arguments.output_dir)
    if directory.exists() and not directory.is_dir():
        raise UsageError("the output directory path exists and is not a directory")

    locale = arguments.locale or detect(os.environ)

    export = reader.read(Path(arguments.export))
    print(f"read: export recognized, schema version {export.schema_version}")
    print(f"locale: {locale}")
    report = aggregate.build(
        export,
        aggregate.Options(
            cpm=arguments.cpm,
            currency=arguments.currency,
            demographics=arguments.demographics,
            description=arguments.description,
            hidden=frozenset(arguments.hide),
            locale=locale,
            name=arguments.name,
            photo=arguments.photo is not None,
            theme=arguments.theme,
            topics=tuple(arguments.topic),
            period_from=arguments.period_from,
            period_to=arguments.period_to,
            year=arguments.year,
        ),
    )

    return _write(arguments, present(report), "linkedin", downloaded)


def _github(arguments: argparse.Namespace, downloaded: bytes | None) -> int:
    from year_wrap.github import present, reader
    from year_wrap.text import detect

    if len(arguments.topic) > MAX_TOPICS:
        raise UsageError(f"at most {MAX_TOPICS} topics can be drawn")
    directory = Path(arguments.output_dir)
    if directory.exists() and not directory.is_dir():
        raise UsageError("the output directory path exists and is not a directory")

    locale = arguments.locale or detect(os.environ)
    contributions = reader.read(Path(arguments.export))
    print("read: contributions file recognized")
    print(f"locale: {locale}")
    review = present.build(
        contributions,
        present.Options(
            description=arguments.description,
            hidden=frozenset(arguments.hide),
            locale=locale,
            name=arguments.name,
            photo=arguments.photo is not None,
            theme=arguments.theme,
            topics=tuple(arguments.topic),
        ),
    )
    return _write(arguments, review, "github", downloaded)


def _page(arguments: argparse.Namespace, downloaded: bytes | None) -> int:
    from year_wrap.linkedin import page_present, page_reader
    from year_wrap.text import detect

    directory = Path(arguments.output_dir)
    if directory.exists() and not directory.is_dir():
        raise UsageError("the output directory path exists and is not a directory")

    locale = arguments.locale or detect(os.environ)
    content = page_reader.read(Path(arguments.export))
    print("read: page export recognized")
    print(f"locale: {locale}")
    review = page_present.build(
        content,
        page_present.Options(
            description=arguments.description,
            hidden=frozenset(arguments.hide),
            locale=locale,
            name=arguments.name,
            photo=arguments.photo is not None,
            theme=arguments.theme,
        ),
    )
    return _write(arguments, review, "linkedin", downloaded)


def _repository(arguments: argparse.Namespace, downloaded: bytes | None) -> int:
    from year_wrap.github import repo_present, repo_reader
    from year_wrap.text import detect

    directory = Path(arguments.output_dir)
    if directory.exists() and not directory.is_dir():
        raise UsageError("the output directory path exists and is not a directory")

    locale = arguments.locale or detect(os.environ)
    project = repo_reader.read(Path(arguments.export))
    print("read: repository file recognized")
    print(f"locale: {locale}")
    review = repo_present.build(
        project,
        repo_present.Options(
            contributors=arguments.contributors,
            description=arguments.description,
            hidden=frozenset(arguments.hide),
            locale=locale,
            name=arguments.name,
            photo=arguments.photo is not None,
            theme=arguments.theme,
        ),
    )
    return _write(arguments, review, "github", downloaded)


def _slug(text: str) -> str:
    """The letters and digits of ``text`` in lower case, joined by hyphens."""
    words = "".join(letter if letter.isalnum() else " " for letter in text.casefold()).split()
    return "-".join(words)[:MAX_SLUG_LENGTH].strip("-")


def _write(
    arguments: argparse.Namespace, review: Review, platform: str, downloaded: bytes | None
) -> int:
    """Draw ``review`` and write the files. Shared by every source."""
    from year_wrap import encode, summary
    from year_wrap.photo import load as load_photo
    from year_wrap.render import PAGES, THEMES, Card

    # The files are named after the platform, the name on the card, the year
    # the period ends in and the theme, never after the input file:
    # linkedin-jane-example-2026-light.gif. A card without a name has none in
    # its file name either.
    directory = Path(arguments.output_dir)
    parts = [platform, _slug(review.name or ""), str(review.period[1].year), review.theme]
    stem = "-".join(part for part in parts if part)
    names = [f"{stem}.gif"]
    if arguments.summary:
        names.append(f"{stem}.json")
    existing = sorted(name for name in names if (directory / name).exists())
    if existing and not arguments.force:
        raise UsageError(
            f"output already exists ({', '.join(existing)}); pass --force to overwrite"
        )

    # Everything is encoded in memory first, so a failure writes nothing.
    photo = None
    if review.photo:
        photo = load_photo(downloaded or Path(arguments.photo), THEMES[review.theme].ground)
    contents = {f"{stem}.gif": encode.gif([Card(review, page, photo) for page in PAGES])}
    if arguments.summary:
        contents[f"{stem}.json"] = summary.encode(review.summary)

    for block, reason in review.skipped:
        print(f"skipped: {block} ({reason})")
    for warning in review.warnings:
        print(f"warning: {warning}", file=sys.stderr)

    try:
        directory.mkdir(exist_ok=True, parents=True)
        for name in names:
            with open(directory / name, "wb") as stream:
                stream.write(contents[name])
            print(f"wrote: {directory / name}")
    except OSError:
        raise UsageError("the output directory is not writable") from None
    return EXIT_OK
