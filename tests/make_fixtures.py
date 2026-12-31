"""Build synthetic exports in the layout observed in a real LinkedIn export.

The layout (sheet names, header labels, cell types) follows the structure of
one real export, as its ``schema`` report showed it. The values are invented.

Run as a script to regenerate the committed fixtures:

    python tests/make_fixtures.py

Every value comes from a fixed seed. No fixture is, or is derived from, a real
export.
"""

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook

FIXTURES = Path(__file__).parent / "fixtures"

CATEGORIES = {
    "Companies": ("Example Corp", "Sample Industries", "Placeholder Ltd"),
    "Company size": ("10,001+ employees", "51-200 employees", "1001-5000 employees"),
    "Industries": ("Software Development", "IT Services and IT Consulting", "Higher Education"),
    "Job titles": ("Software Engineer", "Founder", "Product Manager"),
    "Locations": ("Example City Area", "Sampleville", "Greater Placeholder Region"),
    "Seniority": ("Senior", "Entry", "Director"),
}

type Grid = list[list[object]]


# The order of the sheets in the workbook, as observed.
SHEET_ORDER = (
    "DISCOVERY",
    "ENGAGEMENT",
    "MOST RECENT POSTS",
    "TOP POSTS",
    "FOLLOWERS",
    "AUDIENCE DEMOGRAPHICS",
    "CONTENT DEMOGRAPHICS",
    "DEMOGRAPHICS",
    "DEMOGRAPHICS 2",
)

RECENT_POSTS_HEADER = [
    "Post URL",
    "Post Publish Date",
    "Post type",
    "Impressions",
    "Impressions (in-network)",
    "Impressions (out-of-network)",
    "Members reached",
    "Views",
    "Email sends",
    "Email open rate",
    "Followers gained",
    "Profile viewers",
    "Reactions",
    "Comments",
    "Reposts",
    "Saves",
    "Sends",
    "Custom button engagements",
]


@dataclass
class Spec:
    """What to generate. The defaults give the observed layout with typed cells."""

    date_style: str = "cell"
    days: int = 365
    # 0: the observed pair, AUDIENCE DEMOGRAPHICS and CONTENT DEMOGRAPHICS.
    # 1: one sheet named DEMOGRAPHICS. 2: that sheet split over two.
    demographics_sheets: int = 0
    long_values: bool = False
    # Index of a day whose engagements are negative, as LinkedIn reports when
    # reactions are withdrawn.
    negative_day: int | None = None
    # "cell" for numbers, "text" for digits as text, "grouped" for text with
    # thousands separators.
    number_style: str = "cell"
    # How many posts are missing from the engagements table of TOP POSTS.
    posts_without_engagements: int = 0
    scale: int = 1
    seed: int = 20261229
    sheets: frozenset[str] = frozenset(
        {
            "DEMOGRAPHICS",
            "DISCOVERY",
            "ENGAGEMENT",
            "FOLLOWERS",
            "MOST RECENT POSTS",
            "TOP POSTS",
        }
    )
    start: date = date(2026, 1, 1)
    total_offset: int = 0
    extra: dict[str, Grid] = field(default_factory=dict)


def write_date(day: date, style: str) -> object:
    """Write a date the way ``style`` says: a date cell or one of the text forms."""
    if style == "cell":
        return day
    if style == "dmy":
        return f"{day.day}/{day.month}/{day.year}"
    if style == "iso":
        return day.isoformat()
    if style == "mdy":
        return f"{day.month}/{day.day}/{day.year}"
    raise ValueError(style)


def grids(spec: Spec) -> dict[str, Grid]:
    """Generate the sheets of one export as grids of cell values."""
    rng = random.Random(spec.seed)
    days = [spec.start + timedelta(days=offset) for offset in range(spec.days)]

    def number(value: int) -> object:
        if spec.number_style == "cell":
            return value
        return f"{value:,}" if spec.number_style == "grouped" else str(value)

    def day_cell(day: date) -> object:
        return write_date(day, spec.date_style)

    impressions = []
    for offset, day in enumerate(days):
        base = 180 + offset * 0.9 + (140 if day.weekday() < 5 else 30)
        spike = rng.choice((1, 1, 1, 1, 1, 1, 2, 5))
        impressions.append(int(base * spike * rng.uniform(0.6, 1.4)) * spec.scale)
    engagements = [int(count * rng.uniform(0.01, 0.05)) for count in impressions]
    if spec.negative_day is not None:
        engagements[spec.negative_day] = -3 * spec.scale
    followers = [rng.randint(0, 9) * spec.scale for _ in days]

    posts = []
    for index in range(min(50, max(3, spec.days // 6))):
        published = days[rng.randrange(len(days))]
        views = rng.randint(400, 30_000) * spec.scale
        posts.append(
            (
                f"https://www.linkedin.com/feed/update/urn:li:activity:{7_000_000_000 + index}",
                published,
                views,
                int(views * rng.uniform(0.01, 0.06)),
            )
        )

    first, last = days[0], days[-1]
    result: dict[str, Grid] = {}
    result["DISCOVERY"] = [
        ["Overall Performance", f"{write_date(first, 'mdy')} - {write_date(last, 'mdy')}"],
        ["Impressions", number(sum(impressions) + spec.total_offset)],
        ["Members reached", number(int(sum(impressions) * 0.41))],
    ]
    result["MOST RECENT POSTS"] = [
        list(RECENT_POSTS_HEADER),
        *(
            [
                url,
                day_cell(published),
                "Post",
                number(views),
                "40%",
                "60%",
                number(views // 2),
                None,
                None,
                None,
                number(rng.randint(0, 9)),
                number(rng.randint(0, 99)),
                number(reactions),
                number(reactions // 7),
                number(reactions // 20),
                number(reactions // 30),
                number(reactions // 40),
                None,
            ]
            for url, published, views, reactions in sorted(posts, key=lambda post: post[1])[-3:]
        ),
    ]
    result["ENGAGEMENT"] = [
        ["Date", "Impressions", "Engagements"],
        *(
            [day_cell(day), number(views), number(reactions)]
            for day, views, reactions in zip(days, impressions, engagements, strict=True)
        ),
    ]
    by_impressions = sorted(posts, key=lambda post: -post[2])
    by_engagements = sorted(posts, key=lambda post: -post[3])
    # The engagements table lists fewer posts than the impressions table.
    by_engagements = by_engagements[: len(posts) - spec.posts_without_engagements]
    post_rows: Grid = []
    for index, right in enumerate(by_impressions):
        left: list[object] = [None, None, None]
        if index < len(by_engagements):
            post = by_engagements[index]
            left = [post[0], day_cell(post[1]), number(post[3])]
        post_rows.append([*left, None, right[0], day_cell(right[1]), number(right[2])])
    result["TOP POSTS"] = [
        ["Maximum of 50 posts available to include in this list"],
        [],
        [
            "Post URL",
            "Post Publish Date",
            "Engagements",
            None,
            "Post URL",
            "Post Publish Date",
            "Impressions",
        ],
        *post_rows,
    ]
    result["FOLLOWERS"] = [
        [f"Total followers on {write_date(last, 'mdy')}", number(4_200 * spec.scale)],
        [],
        ["Date", "New followers"],
        *([day_cell(day), number(count)] for day, count in zip(days, followers, strict=True)),
    ]

    def demographic_rows() -> Grid:
        rows: Grid = []
        for category, values in CATEGORIES.items():
            for position, value in enumerate(values):
                share = "< 1%" if position == 2 else f"{rng.randint(2, 30)}%"
                if spec.long_values:
                    value = f"{value} and a deliberately long description that cannot fit " * 2
                rows.append([category, value.strip(), share])
        return rows

    header: list[object] = ["Top Demographics", "Value", "Percentage"]
    demographic_sheets: dict[str, Grid] = {}
    if spec.demographics_sheets == 0:
        demographic_sheets["AUDIENCE DEMOGRAPHICS"] = [list(header), *demographic_rows()]
        demographic_sheets["CONTENT DEMOGRAPHICS"] = [list(header), *demographic_rows()]
    else:
        rows = demographic_rows()
        half = len(rows) // 2 if spec.demographics_sheets == 2 else len(rows)
        demographic_sheets["DEMOGRAPHICS"] = [list(header), *rows[:half]]
        if spec.demographics_sheets == 2:
            demographic_sheets["DEMOGRAPHICS 2"] = [list(header), *rows[half:]]
    if "DEMOGRAPHICS" in spec.sheets:
        result.update(demographic_sheets)

    kept = {
        title: result[title]
        for title in SHEET_ORDER
        if title in result and (title in spec.sheets or title in demographic_sheets)
    }
    kept.update(spec.extra)
    return kept


def save(sheets: dict[str, Grid], path: Path) -> None:
    """Write grids as an XLSX workbook."""
    book = Workbook()
    book.remove(book.worksheets[0])
    for title, grid in sheets.items():
        sheet = book.create_sheet(title)
        for row in grid:
            sheet.append(row)
    book.save(path)


# One of them with a long name, and more than the card shows.
LANGUAGES = ("Python", "TypeScript", "Go", "Jupyter Notebook", "Rust", "Shell", "C++")


def github_document(
    *,
    days: int = 365,
    private_repositories: int = 2,
    repositories: int = 8,
    scale: int = 1,
    seed: int = 20261229,
    start: date = date(2026, 1, 1),
) -> dict[str, object]:
    """Generate the answer GitHub gives to the query in the README."""
    rng = random.Random(seed)
    counts = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        busy = day.weekday() < 5
        count = rng.choice((0, 0, 1, 2, 3, 5, 8, 13)) if busy else rng.choice((0, 0, 0, 1, 2))
        counts.append(count * scale)

    # Weeks run from Sunday to Saturday; the first and the last may be short.
    weeks: list[dict[str, object]] = []
    current: list[dict[str, object]] = []
    for offset, count in enumerate(counts):
        day = start + timedelta(days=offset)
        if day.weekday() == 6 and current:
            weeks.append({"contributionDays": current})
            current = []
        current.append({"contributionCount": count, "date": day.isoformat()})
    weeks.append({"contributionDays": current})

    def by_repository(most: int, listed: range) -> list[dict[str, object]]:
        return [
            {
                "contributions": {"totalCount": rng.randint(1, most) * scale},
                "repository": {
                    "isPrivate": index < private_repositories,
                    "nameWithOwner": (
                        f"example-private/secret-project-{index}"
                        if index < private_repositories
                        else f"example-org/sample-repository-{index}"
                    ),
                    "languages": {
                        "edges": [
                            {
                                "node": {"name": LANGUAGES[(index + place) % len(LANGUAGES)]},
                                "size": size * scale,
                            }
                            for place, size in enumerate((60_000, 30_000, 10_000))
                            if index != 4
                        ]
                    },
                },
            }
            for index in listed
        ]

    everywhere = range(repositories)
    total = sum(counts)
    return {
        "data": {
            "pullRequestsMerged": {"issueCount": int(total * 0.09)},
            "viewer": {
                "avatarUrl": "https://avatars.example/u/1?v=4",
                "bio": "Maintainer of sample repositories. Writes about example things.",
                "company": "Sample Works",
                "contributionsCollection": {
                    "commitContributionsByRepository": by_repository(400, everywhere),
                    "contributionCalendar": {"totalContributions": total, "weeks": weeks},
                    "endedAt": f"{(start + timedelta(days=days - 1)).isoformat()}T23:59:59Z",
                    "issueContributionsByRepository": by_repository(20, everywhere[::2]),
                    "pullRequestContributionsByRepository": by_repository(60, everywhere),
                    "pullRequestReviewContributionsByRepository": by_repository(
                        90, everywhere[1::2]
                    ),
                    "restrictedContributionsCount": total // 10,
                    "startedAt": f"{start.isoformat()}T00:00:00Z",
                    "totalCommitContributions": int(total * 0.6),
                    "totalIssueContributions": int(total * 0.05),
                    "totalPullRequestContributions": int(total * 0.1),
                    "totalPullRequestReviewContributions": int(total * 0.15),
                    "totalRepositoriesWithContributedCommits": repositories,
                    "totalRepositoryContributions": 6 * scale,
                },
                "login": "jane-example",
                "name": "Jane Example",
            },
        }
    }


def repository_documents(
    *,
    days: int = 365,
    page: int = 100,
    scale: int = 1,
    seed: int = 20261230,
    start: date = date(2026, 1, 1),
) -> list[dict[str, object]]:
    """Generate the answers GitHub gives to the repository queries in the README.

    The pages of commits come first, latest commit first, then one page of pull
    requests with their reviews, one of issues, one of stars, one of forks, and
    one of the commits of the year before.
    """
    rng = random.Random(seed)
    people = [f"sample-person-{index}" for index in range(12)] + ["sample-app[bot]"]
    commits: list[dict[str, object]] = []
    for offset in reversed(range(days)):
        day = start + timedelta(days=offset)
        busy = day.weekday() < 5
        for _ in range(rng.choice((0, 1, 2, 3, 5, 8)) if busy else rng.choice((0, 0, 1))):
            # People join over the year: one more every twenty days.
            joined = [*people[: 3 + offset // 20], people[-1]]
            login = rng.choice(joined + joined[:3] * 4)
            commits.append(
                {
                    "additions": rng.randint(1, 400) * scale,
                    "author": {"user": {"login": login} if rng.random() > 0.05 else None},
                    "committedDate": f"{day.isoformat()}T{rng.randint(0, 23):02}:15:00Z",
                    "deletions": rng.randint(0, 200) * scale,
                }
            )
    end = start + timedelta(days=days - 1)
    header: dict[str, object] = {
        "description": "A sample repository for example things, with a description.",
        "isPrivate": False,
        "languages": {
            "edges": [
                {"node": {"name": name}, "size": (len(LANGUAGES) - index) ** 3 * 10_000 * scale}
                for index, name in enumerate(LANGUAGES)
            ]
        },
        "nameWithOwner": "example-org/sample-repository",
        "releases": {
            "nodes": [
                {
                    "isDraft": index == 3,
                    "publishedAt": f"{(end - timedelta(days=index * 25)).isoformat()}T10:00:00Z",
                }
                for index in range(20)
            ]
        },
    }
    documents: list[dict[str, object]] = []
    for first in range(0, len(commits), page):
        last = first + page >= len(commits)
        history = {
            "nodes": commits[first : first + page],
            "pageInfo": {"endCursor": f"cursor-{first}", "hasNextPage": not last},
            "totalCount": len(commits),
        }
        documents.append(
            {
                "data": {
                    "issuesClosed": {"issueCount": 310 * scale},
                    "issuesClosedBefore": {"issueCount": 280 * scale},
                    "pullRequestsMerged": {"issueCount": 540 * scale},
                    "pullRequestsMergedBefore": {"issueCount": 600 * scale},
                    "repository": {**header, "defaultBranchRef": {"target": {"history": history}}},
                }
            }
        )
    # Of a different stream, so that the figures drawn before it stay as they were.
    other = random.Random(seed + 1)

    def moment(spread: int) -> str:
        return f"{(end - timedelta(days=other.randint(0, spread))).isoformat()}T11:00:00Z"

    def account(login: str) -> dict[str, object]:
        return {"__typename": "Bot" if login == "sample-app" else "User", "login": login}

    def reviews(author: str) -> dict[str, object]:
        # The author's replies and the reviews of an app are among them, and
        # one still being written.
        nodes: list[dict[str, object]] = [
            {
                "author": account(other.choice([*people[:6], author, "sample-app"])),
                "submittedAt": moment(days - 1),
            }
            for _ in range(other.randint(0, 4))
        ]
        if other.random() < 0.05:
            nodes.append({"author": account(people[0]), "submittedAt": None})
        return {"nodes": nodes, "totalCount": len(nodes)}

    pulls = []
    for _ in range(60):
        author = other.choice([*people[:12], "sample-app"])
        pulls.append(
            {"author": account(author), "createdAt": moment(500), "reviews": reviews(author)}
        )
    documents.append(
        {
            "data": {
                "repository": {
                    "pullRequests": {
                        "nodes": pulls,
                        "pageInfo": {"endCursor": "cursor-pulls", "hasNextPage": False},
                    }
                }
            }
        }
    )
    opened = [
        {
            "author": account(other.choice([*people[:12], "sample-app"])) if index else None,
            "createdAt": moment(days - 1),
        }
        for index in range(45)
    ]
    documents.append(
        {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": opened,
                        "pageInfo": {"endCursor": "cursor-issues", "hasNextPage": False},
                    }
                }
            }
        }
    )
    stars = [
        {"starredAt": f"{(end - timedelta(days=rng.randint(0, 500))).isoformat()}T08:00:00Z"}
        for _ in range(90)
    ]
    documents.append(
        {
            "data": {
                "repository": {
                    "stargazers": {
                        "edges": stars,
                        "pageInfo": {"endCursor": "cursor-stars", "hasNextPage": False},
                    }
                }
            }
        }
    )
    forks = [
        {"createdAt": f"{(end - timedelta(days=rng.randint(0, 500))).isoformat()}T09:00:00Z"}
        for _ in range(40)
    ]
    documents.append(
        {
            "data": {
                "repository": {
                    "forks": {
                        "nodes": forks,
                        "pageInfo": {"endCursor": "cursor-forks", "hasNextPage": False},
                    }
                }
            }
        }
    )
    # The year before had nine of the people, and the app.
    before = []
    for _ in range(300):
        day = start - timedelta(days=rng.randint(1, 365))
        login = rng.choice([*people[:9], people[-1]])
        before.append(
            {"author": {"user": {"login": login}}, "committedDate": f"{day.isoformat()}T12:00:00Z"}
        )
    documents.append(
        {
            "data": {
                "previous": {
                    "defaultBranchRef": {
                        "target": {
                            "history": {
                                "nodes": before,
                                "pageInfo": {"endCursor": "cursor-before", "hasNextPage": False},
                            }
                        }
                    }
                }
            }
        }
    )
    return documents


def organization_documents(
    *, days: int = 365, private: int | None = 1, repositories: int = 4, scale: int = 1
) -> list[dict[str, object]]:
    """Generate the answers GitHub gives to the organization queries of the script.

    What the organization says of itself comes first, then the answers about
    each repository, as ``repository_documents`` makes them. Each repository
    is quieter than the one before it, the same people work in all of them,
    and the one at ``private`` is private.
    """
    documents: list[dict[str, object]] = [
        {
            "data": {
                "organization": {
                    "description": "A sample organization for example things.",
                    "login": "example-org",
                    "name": "Example Organization",
                }
            }
        },
        # Written by the script: how far back the lists of stars and forks reach.
        {"data": {"fetched": {"since": "2025-01-01", "until": "2026-12-31"}}},
    ]
    for index in range(repositories):
        answers: list[Any] = repository_documents(
            days=days // (index + 1), page=1_000, scale=scale, seed=20261231 + index
        )
        for answer in answers:
            data = answer["data"]
            described = data["repository"] if "repository" in data else data["previous"]
            described["nameWithOwner"] = f"example-org/sample-repository-{index}"
            if "description" in described:
                # The first is older than the year, and the others were made in it.
                made = date(2026, 2 * index, 10) if 0 < index < 7 else date(2024, 5, 1)
                described["createdAt"] = f"{made.isoformat()}T09:30:00Z"
            if "isPrivate" in described:
                described["isPrivate"] = index == private
        documents.extend(answers)
    return documents


PAGE_METRICS = (
    "Date",
    "Impressions (organic)",
    "Impressions (sponsored)",
    "Impressions (total)",
    "Unique impressions (organic)",
    "Clicks (organic)",
    "Clicks (sponsored)",
    "Clicks (total)",
    "Reactions (organic)",
    "Reactions (sponsored)",
    "Reactions (total)",
    "Comments (organic)",
    "Comments (sponsored)",
    "Comments (total)",
    "Reposts (organic)",
    "Reposts (sponsored)",
    "Reposts (total)",
    "Engagement rate (organic)",
    "Engagement rate (sponsored)",
    "Engagement rate (total)",
)
PAGE_POSTS = (
    "Post title",
    "Post link",
    "Post type",
    "Campaign name",
    "Posted by",
    "Created date",
    "Campaign start date",
    "Campaign end date",
    "Audience",
    "Impressions",
    "Views",
    "Offsite Views",
    "Clicks",
    "Click through rate (CTR)",
    "Likes",
    "Comments",
    "Reposts",
    "Follows",
    "Engagement rate",
    "Content Type",
)


def page_grids(
    *,
    days: int = 362,
    posts: int = 10,
    scale: int = 1,
    seed: int = 20261230,
    start: date = date(2026, 1, 1),
) -> dict[str, Grid]:
    """Generate the content export of a page, in the layout observed on 2026-12-30.

    A note in row 1, the labels in row 2, dates as month/day/year text and
    numbers as numbers. One day has more reposts withdrawn than made.
    """
    rng = random.Random(seed)
    note = "Sample note about the figures of the export, as LinkedIn writes one."
    metrics: Grid = [[note], list(PAGE_METRICS)]
    for offset in range(days):
        day = start + timedelta(days=offset)
        organic = rng.randint(20, 900) * scale
        sponsored = rng.choice((0, 0, 0, 150)) * scale
        clicks, reactions = rng.randint(0, 40) * scale, rng.randint(0, 25) * scale
        comments = rng.randint(0, 6) * scale
        reposts = -1 if offset == 40 else rng.randint(0, 4) * scale
        total = organic + sponsored
        rate = (clicks + reactions + comments + reposts) / total
        metrics.append(
            [
                day.strftime("%m/%d/%Y"),
                float(organic),
                float(sponsored),
                float(total),
                float(organic // 2),
                float(clicks),
                0.0,
                float(clicks),
                float(reactions),
                0.0,
                float(reactions),
                float(comments),
                0.0,
                float(comments),
                float(reposts),
                0.0,
                float(reposts),
                rate,
                0.0,
                rate,
            ]
        )
    listed: Grid = [[note], list(PAGE_POSTS)]
    for index in range(posts):
        created = start + timedelta(days=rng.randrange(days))
        seen = rng.randint(200, 9000) * scale
        listed.append(
            [
                f"SENTINEL-POST-TITLE {index}",
                f"https://www.linkedin.example/feed/update/SENTINEL-POST-LINK-{index}",
                "Organic",
                "",
                "SENTINEL-POST-AUTHOR",
                created.strftime("%m/%d/%Y"),
                "",
                "",
                "All followers",
                float(seen),
                "",
                "",
                float(seen // 20),
                0.05,
                float(seen // 40),
                float(index),
                float(index // 2),
                "",
                0.08,
                "",
            ]
        )
    return {"Metrics": metrics, "All posts": listed}


def save_json(document: object, path: Path) -> None:
    """Write a document the way ``gh`` prints it: one line of JSON."""
    path.write_text(json.dumps(document, sort_keys=True) + "\n", encoding="utf-8")


COMMITTED_JSON = {
    "github.json": github_document(),
    "github-worst-case.json": github_document(scale=97_531, seed=7, start=date(2025, 12, 30)),
    "organization.json": organization_documents(),
    # The pages as one list, which is what gh writes with --slurp.
    "repository.json": repository_documents(),
}

COMMITTED = {
    # The observed layout: every date and number stored as text, one day with
    # negative engagements, fewer posts in the engagements table.
    "standard.xlsx": Spec(
        date_style="mdy",
        negative_day=235,
        number_style="text",
        posts_without_engagements=16,
    ),
    "worst-case.xlsx": Spec(
        date_style="mdy",
        long_values=True,
        number_style="grouped",
        scale=97_531,
        seed=7,
        start=date(2025, 12, 30),
    ),
}


def main() -> None:
    """Regenerate the committed fixtures."""
    FIXTURES.mkdir(exist_ok=True)
    for name, spec in COMMITTED.items():
        save(grids(spec), FIXTURES / name)
    for name, document in COMMITTED_JSON.items():
        save_json(document, FIXTURES / name)


if __name__ == "__main__":
    main()
