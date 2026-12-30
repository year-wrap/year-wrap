# year-wrap

A year-in-review card from your own data, made on your own machine. It reads
one file that you obtained yourself and writes one looping GIF, 1080x1350.

| Source | File you provide | Command | Steps |
| --- | --- | --- | --- |
| GitHub, you | JSON, saved with one `gh` command | `year-wrap github-profile` | [GitHub](#github) |
| GitHub, one repository | JSON, saved with two `gh` commands | `year-wrap github-repository` | [GitHub repository](#github-repository) |
| LinkedIn | XLSX, from the "Export" button of your analytics | `year-wrap linkedin-profile` | [LinkedIn](#linkedin) |
| LinkedIn, a page | XLSX, from the "Export" button of the page's content analytics | `year-wrap linkedin-page` | [LinkedIn page](#linkedin-page) |

The tool logs in to nothing, posts nothing and uses no AI. It makes no network
request, with one exception that you choose: a [photo given as a
URL](#a-photo-from-a-url).

This project is not affiliated with, endorsed by or connected to GitHub or
LinkedIn. The names are used only to say where the data comes from.

## What it does

The animation plays three screens:

| Screen | GitHub | LinkedIn |
| --- | --- | --- |
| 1. Intro | Photo, name, bio, and contributions counting up | Photo, name, description, and impressions counting up |
| 2. Over the year | Cumulative curve of contributions; commits, pull requests opened and merged, issues, reviews and private contributions; top five languages; your topics | Cumulative curve of impressions; new followers, engagements, members reached; new followers and engagements per month; your topics |
| 3. In detail | Active days, longest streak, repositories, repositories created, best day; contributions per month and per weekday; top three public repositories by contributions | Engagement rate, average impressions per day, best day; impressions per month and per weekday; top five posts by impressions (date and figures only); who saw your posts, if you turn it on |

A [repository card](#github-repository) has the same three screens about one
project: commits counting up; the curve of commits with contributors, active
days, lines added, and commits per month and per weekday; then pull requests
merged, issues closed, releases, new stars and new forks, the growth of stars
and contributors, forks per month and the languages of the code.

The GIF opens on the finished first screen, so a preview that shows one frame
shows a card. Each screen moves for about two seconds and is then held for 2.5,
4 and 5 seconds.

The photo and topics appear only if you pass them, and so does the LinkedIn
description. Every screen ends with a footer such as "GitHub 2026 Year In Review
• <https://year-wrap.github.io>", or "GitHub 2026 In Review" when the period is
shorter than 360 days. A period with more than 31 days in an earlier year names
both: "2025–2026". `--hide period` removes the footer, address included.

## Install

You need Python 3.15, on Linux, macOS or Windows. The tests run on Linux only.

From PyPI:

```sh
pip install year-wrap
```

Or from a checkout of this repository, with every dependency pinned by hash:

```sh
python3.15 -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r requirements.txt
pip install --no-deps .
```

On Windows, create the environment with `py -3.15 -m venv .venv` and activate
it with `.venv\Scripts\activate`.

With [uv](https://docs.astral.sh/uv/) instead: run `uv sync --locked --no-dev`,
then put `uv run --no-dev` before each `year-wrap` command below.

Check that it works:

```sh
year-wrap --version
```

## GitHub

The tool does not call GitHub. You fetch your own data with the
[GitHub CLI](https://cli.github.com), and the tool reads the file.

### Step 1: Sign in to the GitHub CLI

Install `gh`, then check that it is signed in to the right account:

```sh
gh auth status
```

If it is not, run `gh auth login`.

### Step 2: Save your contributions

Set the dates to the year you want, in the first two variables and in the
search line, and run:

```sh
gh api graphql \
  -f from=2026-01-01T00:00:00Z -f to=2026-12-31T23:59:59Z \
  -f merged='author:@me is:pr is:merged merged:2026-01-01..2026-12-31' \
  -f query='
query($from: DateTime!, $to: DateTime!, $merged: String!) {
  viewer {
    login
    name
    bio
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalRepositoriesWithContributedCommits
      totalRepositoryContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
      restrictedContributionsCount
      commitContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate primaryLanguage { name } }
        contributions { totalCount }
      }
      issueContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate primaryLanguage { name } }
        contributions { totalCount }
      }
      pullRequestContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate primaryLanguage { name } }
        contributions { totalCount }
      }
      pullRequestReviewContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate primaryLanguage { name } }
        contributions { totalCount }
      }
    }
  }
  pullRequestsMerged: search(query: $merged, type: ISSUE) { issueCount }
}' > github-2026.json
```

- `from` and `to` also set the period of the card. GitHub allows at most one
  year per query.
- If the year is not over, set `to` and the end of the search to today.
  Otherwise the days to come are in the file as zeros.
- `viewer` is you, so the counts include your private contributions if your
  token can see them.
- On Windows, use PowerShell 7. Older versions save the file in an encoding the
  tool does not read.

The file holds your contribution counts per day, and may name private
repositories. Keep it out of public places; git does not ignore it for you.

### Step 3: Make the card

```sh
year-wrap github-profile github-2026.json
```

This writes `output/github-<your name>-2026-dark.gif` and prints its path. Your
name and bio come from the file.

### Step 4: Adjust it (optional)

Print the address of your avatar:

```sh
gh api user --jq .avatar_url
```

Then pass it with any other [options](#options):

```sh
year-wrap github-profile github-2026.json --force --theme light \
  --photo "https://avatars.githubusercontent.com/u/<your id>?v=4" \
  --topic Python --topic Security
```

### What you can hide

Pass `--hide` with any of these names:

| Screen | Blocks |
| --- | --- |
| Intro | `description`, `name`, `photo` |
| Intro and over the year | `contributions` |
| Over the year | `commits`, `issues`, `languages`, `private`, `pull-requests`, `pull-requests-merged`, `reviews`, `topics` |
| In detail | `active-days`, `best-day`, `monthly-contributions`, `repositories`, `repositories-created`, `streak`, `top-repositories`, `weekday-contributions` |
| All | `period` (the footer) |

Top repositories are ranked by commits, issues, pull requests and reviews
together. Languages are weighted the same way: each contribution counts for the
main language of its repository, because GitHub does not report what you wrote
in each language. Private repositories count toward languages; pass
`--hide languages` if that tells too much.

"Pull requests" counts those you opened in the period. "PRs merged" counts
yours that were merged in it, whenever you opened them, so it can be the larger
of the two.

A file saved with an older command lacks some of this. The tool says so, and
saving the file again fixes it.

"Private" counts the contributions that GitHub tells your token nothing about
but their number, such as those in an organization that has not approved the
GitHub CLI. They are missing from the other figures, the top repositories and
the languages. Private work your token can see is counted in those instead. The
figures can add up to a little less than the total, which also counts the
repositories you created.

Private repositories are never named. Their contributions count in the totals, but
only public repositories appear in the list, and the JSON summary names none at
all. A repository the file does not mark as public is treated as private.

## GitHub repository

A card about one repository instead of one person: any repository your `gh`
account can read. The tool does not call GitHub here either. Sign in as in
[step 1 above](#step-1-sign-in-to-the-github-cli).

### Step 1: Save the commits

Set the owner, the name and the dates, in the variables and in the four search
lines, and run. The two lines ending in `Before` take the same dates a year
earlier, for the comparison with the year before:

```sh
gh api graphql --paginate \
  -f owner=OWNER -f name=NAME \
  -f since=2026-01-01T00:00:00Z -f until=2026-12-31T23:59:59Z \
  -f merged='repo:OWNER/NAME is:pr is:merged merged:2026-01-01..2026-12-31' \
  -f closed='repo:OWNER/NAME is:issue is:closed closed:2026-01-01..2026-12-31' \
  -f mergedBefore='repo:OWNER/NAME is:pr is:merged merged:2025-01-01..2025-12-31' \
  -f closedBefore='repo:OWNER/NAME is:issue is:closed closed:2025-01-01..2025-12-31' \
  -f query='
query($owner: String!, $name: String!, $since: GitTimestamp!, $until: GitTimestamp!,
      $merged: String!, $closed: String!, $mergedBefore: String!, $closedBefore: String!,
      $endCursor: String) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    description
    isPrivate
    languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
      edges { size node { name } }
    }
    releases(first: 100, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { publishedAt isDraft }
    }
    defaultBranchRef { target { ... on Commit {
      history(first: 100, since: $since, until: $until, after: $endCursor) {
        totalCount
        pageInfo { hasNextPage endCursor }
        nodes { committedDate additions deletions author { user { login } } }
      }
    } } }
  }
  issuesClosed: search(query: $closed, type: ISSUE) { issueCount }
  pullRequestsMerged: search(query: $merged, type: ISSUE) { issueCount }
  issuesClosedBefore: search(query: $closedBefore, type: ISSUE) { issueCount }
  pullRequestsMergedBefore: search(query: $mergedBefore, type: ISSUE) { issueCount }
}' > repository-2026.json
```

- `--paginate` fetches the commits a hundred at a time. Allow about a minute
  for every 1,500 commits.
- Only the default branch is counted.
- The file names the account of every commit author. Keep it out of public
  places if the repository is private.

### Step 2: Add the stars

This appends to the same file; note the `>>`. Skip it to leave stars off the
card.

```sh
gh api graphql --paginate -f owner=OWNER -f name=NAME -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    stargazers(first: 100, after: $endCursor, orderBy: {field: STARRED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      edges { starredAt }
    }
  }
}' >> repository-2026.json
```

It fetches every star the repository ever got, a hundred at a time, and the
tool counts those of the period. On a repository with tens of thousands of
stars this takes a while.

### Step 3: Add the forks

This appends to the same file too. Skip it to leave forks off the card.

```sh
gh api graphql --paginate -f owner=OWNER -f name=NAME -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    forks(first: 100, after: $endCursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { createdAt }
    }
  }
}' >> repository-2026.json
```

It fetches the date of every fork that still exists, and the tool counts those
of the period.

### Step 4: Add the contributors of the year before

This appends to the same file too. Set the dates to the year before. Skip it to
leave the change in contributors off the card.

```sh
gh api graphql --paginate -f owner=OWNER -f name=NAME \
  -f since=2025-01-01T00:00:00Z -f until=2025-12-31T23:59:59Z -f query='
query($owner: String!, $name: String!, $since: GitTimestamp!, $until: GitTimestamp!,
      $endCursor: String) {
  previous: repository(owner: $owner, name: $name) {
    defaultBranchRef { target { ... on Commit {
      history(first: 100, since: $since, until: $until, after: $endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes { committedDate author { user { login } } }
      }
    } } }
  }
}' >> repository-2026.json
```

It fetches the day and the author of every commit of that year, which is how
GitHub lets contributors be counted.

### Step 5: Make the card

```sh
year-wrap github-repository repository-2026.json
```

This writes `output/github-<owner>-<name>-2026-dark.gif`. The name and the
description come from the file. For a picture, print the avatar of the owner and
pass it:

```sh
gh api repos/OWNER/NAME --jq .owner.avatar_url
year-wrap github-repository repository-2026.json --force --photo "<that address>"
```

The period ends on the day of the last commit (or of a later star, fork or release
in the same year) and starts on 1 January of that year. If the commits reach back
into an earlier year, it starts on the day of the first one.

### The year before

Pull requests merged, issues closed and contributors show how they compare
with the year before, such as "+12%", in place of their icon. A rise of ten
times or more is written as a multiple, such as "12×". Nothing is shown for a
figure the file does not have for the year before, or that was zero then.

Contributors are compared over the same days a year earlier, so a card made in
October compares January to October of both years. The two searches cannot be
checked that way: give them the same span of dates yourself. Pass
`--hide previous-year` to leave the comparisons off.

### Naming contributors

The card counts contributors and names none. Pass `--contributors` to list the
five accounts with the most commits; this puts other people on your card, so it
is your choice. Accounts of apps, such as dependency bots, are neither counted
nor listed. A commit whose author has no GitHub account is counted as a commit
but not as a contributor.

### What you can hide

| Screen | Blocks |
| --- | --- |
| Intro | `description`, `name`, `photo` |
| Intro and over the year | `commits` |
| Over the year | `active-days`, `best-day`, `contributors`, `lines`, `monthly-commits`, `weekday-commits` |
| In detail | `contributors-growth`, `forks`, `issues`, `languages`, `monthly-forks`, `pull-requests`, `releases`, `stars`, `stars-growth`, `top-contributors` |
| All | `period` (the footer), `previous-year` (the comparisons) |

The curve of contributors adds each one on the day of their first commit in the
period. The file does not reach back before it, so the curve cannot tell who is
new to the repository.

Languages are shares of the bytes of code GitHub finds in the repository today,
not of the year's changes. Releases are those published in the period, drafts
left out; GitHub lists the latest 100, and the tool warns if that may not
reach back to the start of the period.

## LinkedIn

The tool never contacts LinkedIn. You download the export, and the tool reads
it. Only personal profiles in English are supported.

### Step 1: Export your analytics

1. On LinkedIn, open your profile and find the Analytics section.
2. Open "Post impressions". This is the content analytics page.
3. Choose the date range. "Past 365 days" is the longest.
4. Press "Export". LinkedIn downloads an `.xlsx` file.

LinkedIn may move these controls. The tool needs only the downloaded file.

### Step 2: Keep the file name

LinkedIn puts your name in it, and that is where the card takes it from:
`AggregateAnalytics_Jane Doe_2026-01-01_2026-12-29.xlsx` gives "Jane Doe". If
you rename the file, pass `--name` instead.

### Step 3: Make the card

```sh
year-wrap linkedin-profile "path/to/AggregateAnalytics_Jane Doe_2026-01-01_2026-12-29.xlsx"
```

This writes `output/linkedin-<your name>-2026-dark.gif` and prints its
path.

### Step 4: Adjust it (optional)

The export holds no photo, headline or topics, so you type them:

```sh
year-wrap linkedin-profile "path/to/AggregateAnalytics_Jane Doe_2026-01-01_2026-12-29.xlsx" \
  --force --theme light --photo path/to/photo.jpg \
  --description "Staff engineer and open source maintainer" \
  --topic Python --topic Security
```

These options are for LinkedIn only, on top of the [shared ones](#options):

| Option | Effect |
| --- | --- |
| `--cpm RATE` | Draw an ad-equivalent value at this cost per 1,000 impressions. The card shows the rate and the word "estimate" |
| `--currency CODE` | Three-letter currency code for `--cpm` (default `USD`) |
| `--demographics` | Draw who saw your posts, such as the top job title, industry and company size |
| `--from YYYY-MM-DD`, `--to YYYY-MM-DD` | Draw part of the export |
| `--year YYYY` | Draw one calendar year. Cannot be combined with `--from` or `--to` |

An export of the past 365 days usually spans two calendar years. Pass `--year`
to keep to one; members reached and demographics are then left off, because
they cannot be recomputed for a shorter period.

### What you can hide

Pass `--hide` with any of these names:

| Screen | Blocks |
| --- | --- |
| Intro | `description`, `name`, `photo` |
| Intro and over the year | `impressions` |
| Over the year | `engagements`, `followers`, `monthly-engagements`, `monthly-followers`, `reached`, `topics` |
| In detail | `ad-value`, `best-day`, `daily-average`, `demographics`, `engagement-rate`, `monthly-impressions`, `top-posts`, `weekday-impressions` |
| All | `period` (the footer) |

`ad-value` and `demographics` are off unless you turn them on with `--cpm` and
`--demographics`.

### If the format is not recognized

```sh
year-wrap schema path/to/export.xlsx
```

prints the structure of the file: sheet names, header labels with digits
masked, column types, row counts and the shapes of text cells. It prints no
data values. It is the one command that prints text read from the file, so read
its output before sharing it. Bug reports need this output and never the export
itself.

## LinkedIn page

A card about a page you administer instead of your own profile. The tool never
contacts LinkedIn here either.

### Step 1: Export the content analytics

1. Open the page as an admin and go to Analytics, then Content.
2. Choose the date range, up to a year.
3. Press "Export". LinkedIn downloads an `.xls` file.

### Step 2: Save it as XLSX

The download is in the old `.xls` format, which the tool does not read. Open it
in Excel, Numbers or LibreOffice and save it as `.xlsx`. Change nothing else.

### Step 3: Make the card

The export does not hold the name of the page, so pass it:

```sh
year-wrap linkedin-page page-content.xlsx --name "Your Page" \
  --description "What the page is about" --photo logo.png
```

This writes `output/linkedin-<page name>-2026-dark.gif`. The screens show:

| Screen | Content |
| --- | --- |
| 1. Intro | Picture, name, description, and impressions counting up |
| 2. Over the year | Cumulative curve of impressions; reactions, comments, reposts and clicks; engagements per month |
| 3. In detail | Engagement rate, average impressions per day, best day; impressions per month and per weekday; top five posts by impressions |

- Figures are organic and sponsored together. The JSON summary states the
  sponsored impressions separately.
- Engagements are clicks, reactions, comments and reposts, and the engagement
  rate is engagements per 100 impressions, as LinkedIn counts them for a page.
- A post is shown by its date and figures only. Its title, link and author are
  never read from the file.
- The followers and visitors exports of a page are not read yet.

### What you can hide

| Screen | Blocks |
| --- | --- |
| Intro | `description`, `name`, `photo` |
| Intro and over the year | `impressions` |
| Over the year | `clicks`, `comments`, `monthly-engagements`, `reactions`, `reposts` |
| In detail | `best-day`, `daily-average`, `engagement-rate`, `monthly-impressions`, `top-posts`, `weekday-impressions` |
| All | `period` (the footer) |

## Options

Every source takes these, except that a repository card has no `--topic`. For
the full list, run a command with `--help`, for example
`year-wrap github-profile --help`.

| Option | Effect |
| --- | --- |
| `--description TEXT` | Draw a line about you under your name, up to 160 characters, on at most two lines. For GitHub it replaces your bio |
| `--force` | Overwrite existing output files |
| `--hide BLOCK` | Leave a block off the card; repeatable |
| `--locale CODE` | Use the [number format](#numbers-and-dates) of this locale instead of your system's |
| `--name TEXT` | Draw this name instead of the one from the file |
| `--photo PATH_OR_URL` | Draw a photo of yours (JPEG, PNG or WebP) above your name, cut to a circle. Only its pixels are used; its metadata is not copied |
| `--summary` | Also write the totals as JSON, named like the animation |
| `--theme NAME` | Colors of the card: `dark` (default) or `light` |
| `--topic TEXT` | Draw a main topic of yours on the second screen, up to 24 characters. Repeat for up to 6; they must fit on two lines |

### Input files

Keep the files you draw from in `input/`: the exports from LinkedIn and the JSON
files saved from GitHub. Git ignores that directory, so they cannot be committed
by accident. The commands take a path, so `year-wrap github-profile
input/github-2026.json` works as it stands.

### Output files

The files go to `output/`, or to a directory you name after the input file:
`year-wrap github-profile github-2026.json cards`. They are named
`<source>-<year>-<theme>.gif`, with `.json` for the summary. The year is the one
the period ends in. The names never include yours. Existing files are not
overwritten without `--force`.

Exit codes: 0 success, 1 the input file cannot be used, 2 the options cannot.

### A photo from a URL

`--photo` also takes an `https` URL. That is the only case in which the tool
uses the network, and it is kept narrow:

- One `GET` of the address you typed, sent before your data file is opened, so
  it cannot carry anything from the file. The host you name sees your IP address
  and the URL, as it would from a browser. After the download, every socket is
  blocked.
- No cookie and no login, so only a publicly reachable image works. Plain
  `http`, and a redirect away from `https`, are refused.
- The image is held in memory, never written to disk, and capped at 20 MB.
- The tool prints a `fetched:` line when it has made the request.

Use an address you are entitled to fetch this way. An image address on
LinkedIn's own servers is a request to LinkedIn by an automated tool, which this
project avoids; use a file instead. With a file the tool makes no request at
all.

### Numbers and dates

Numbers follow a locale. Dates and words on the card are in English in every
locale (`May 14, 2026`).

| Locale | Thousands | Millions | Percent |
| --- | --- | --- | --- |
| `de` | 1,7 Tsd. | 25,2 Mio. | 2,9 % |
| `en` | 1.7k | 25.2M | 2.9% |
| `es` | 1,7 mil | 25,2 M | 2,9 % |
| `fr` | 1,7 k | 25,2 M | 2,9 % |
| `pl` | 1,7 tys. | 25,2 mln | 2,9% |
| `uk` | 1,7 тис. | 25,2 млн | 2,9% |

The locale is taken from your system (`LC_ALL`, `LC_NUMERIC`, then `LANG`), and
is `en` when that names a language not in the table. `--locale` overrides it.
The tool prints the locale it used, and the JSON summary records it.

Numbers from 1,000 up are abbreviated by one rule: scaled to thousands,
millions, billions or trillions and rounded half up to one decimal. Smaller
numbers are written in full. The rule is the same on every screen, so a number
looks the same wherever it appears; the JSON summary has the exact figures. A
figure too wide for its place is set in a smaller size, never cut off.

Charts are per calendar month when the period is longer than 92 days, and per
week otherwise; the `monthly-` blocks keep their names either way. The
tallest bar of a chart has the full color and carries its value. The
cumulative curve is smoothed between points that are exact. The engagement
rate is engagements per 100 impressions, rounded half up to one decimal. The
best day is the one with the most impressions or contributions.

The card prints the year, not the exact dates it covers. The exact period is in
the JSON summary.

## As a Claude Code skill

`skill/year-wrap` wraps the same commands. It adds no feature. It needs the tool
installed: `pip install year-wrap` into the Python the agent uses. If the tool
is missing, the skill asks before it installs it. It tells the model
to run the tool and report status and paths, and not to read your data file, the
summary or the images. That is an instruction, not an enforcement: nothing
technical stops a model from opening those files. Paths, option values such as
a display name, and anything you type do pass through the model.

## How to verify the privacy claims

You do not have to take the claims above on trust.

**Run the tests.** `uv sync --locked`, then `uv run pytest`. Among them:

| Claim | Test |
| --- | --- |
| No network once the export is open | The whole suite runs under an audit hook that fails on any `socket.*` event (`tests/conftest.py`). The CLI installs the same hook before it reads the export, in every run (`tests/test_privacy.py`) |
| One request at most, and only if asked | A photo URL is downloaded before the hook goes on and before the export is opened; a failed download stops the run with the export unopened (`tests/test_cli.py`, `tests/test_privacy.py`). The request has no cookie and one header naming the tool (`tests/test_fetch.py`) |
| No networking code elsewhere | Every import in the package is checked against an allowlist. Networking modules are allowed in one file, `fetch.py`, which is loaded only when a photo URL is given. The source is scanned for URL literals; the only one allowed is the address printed in the footer, which is never requested (`tests/test_privacy.py`) |
| Writes stay in the output directory, nothing persists | An audit hook records every path opened for writing during CLI runs with throwaway home and temp directories (`tests/test_privacy.py`) |
| Output never quotes the export | A fixture with a sentinel in every cell is run through every success and failure path; no sentinel reaches standard output or standard error, but for the year in the name of the output file (`tests/test_privacy.py`) |
| The GIF carries only what is drawn | Its blocks are checked against an allowlist: frames, frame timing and the loop marker (`tests/test_render.py`). The name is drawn as pixels and is not written as text into any output file (`tests/test_privacy.py`) |
| No real data in the repository | Fixtures must equal what `tests/make_fixtures.py` regenerates from a fixed seed (`tests/test_repo.py`) |

**Read the dependency list.** Three runtime dependencies, declared in
`pyproject.toml` and pinned with hashes in `requirements.txt`:

- `defusedxml`: hardened XML parsing, used by `openpyxl` when present
- `openpyxl`: reads the XLSX file (and brings `et-xmlfile`)
- `pillow`: reads your photo, draws the card and writes the GIF

A test fails if the declared list differs from this one.

**Turn the network off yourself.** Then the result does not depend on this
project's tests at all:

- Linux: `unshare -r -n year-wrap github-profile github-2026.json`
- macOS: `sandbox-exec -n no-network year-wrap github-profile github-2026.json`
- Any system: disconnect from the network, or run in a container started with
  `--network none`

The same works for `year-wrap linkedin-profile`. The tool needs no network. The
exception is a photo given as a URL, which then fails to download: pass the
photo as a file instead.

## AI use

- The pipeline is deterministic and uses no AI. The same input file, options,
  locale and tool version give byte-identical files.
- No feature of this version generates content with AI, and no code path calls
  a model provider. The JSON summary records this as `"ai_generated": false`.
- The code and documentation of this project were written with AI assistance
  (Claude Code), directed and reviewed by the maintainer.

## Development

You need [uv](https://docs.astral.sh/uv/) and [just](https://just.systems).

```sh
just setup
```

installs the dependencies and the git hooks. The checks then run at every
commit, and the tests before every push. To run them yourself:

| Command | What it does |
| --- | --- |
| `just all` | Everything CI runs |
| `just build` | Build the package and check what is in it |
| `just check` | Lint, format, type and file checks, with [pre-commit](https://pre-commit.com) |
| `just test` | Tests, in parallel. Arguments go to pytest: `just test -k icons` |

Dependencies are pinned to exact versions, and hooks and actions to commits.

## Limitations

Both sources:

- The bundled typeface (Inter) covers Latin, Cyrillic and Greek. A name in
  another script will not draw correctly.
- The locale tables were written by hand from the Unicode CLDR conventions and
  cover six locales. Please report a format that reads wrongly in yours.
- **Your name is drawn by default, and is in the name of the output files.**
  The tool prints the paths of those files, so it prints the name there, in
  lower case with hyphens. Hide it with `--hide name`, which takes it off the
  card and out of the file names. The JSON summary does not hold it.
- With a photo URL the privacy claim is weaker: "one request, before the data
  file is opened" in place of "no request".
- The socket guard runs inside Python. Native code in a dependency could bypass
  it, which is why the dependency list is short and pinned, and why the
  operating-system check above exists.
- Other software on your machine, backups and synced folders can read the
  output directory like any other directory.

GitHub:

- **Your bio is drawn by default**, because it is in the file. Hide it with
  `--hide description`.
- GitHub lists at most 100 repositories for each kind of contribution. If all
  of them are private, no list is drawn.

LinkedIn:

- **The layout was checked against one real export.** Exports of other accounts
  or dates may differ.
- English exports only. Other languages need the header labels from
  `year-wrap schema`.
- Personal profiles only, not company pages.
- **Likes and comments are not drawn.** The export has one combined engagements
  figure per day. It splits reactions from comments only for the few most recent
  posts.
- **Engagements can be negative on a day**, when more reactions were withdrawn
  than given. Such a day lowers the total.
- When you draw part of an export, the top posts are those published inside the
  period, but their figures are the ones LinkedIn exported for the whole window.

## License

Code: MIT, see [LICENSE](LICENSE). Icons: [Lucide](https://lucide.dev), ISC, see
[src/year_wrap/icons-LICENSE.txt](src/year_wrap/icons-LICENSE.txt). Typeface:
Inter, SIL Open Font License, see
[src/year_wrap/fonts/OFL.txt](src/year_wrap/fonts/OFL.txt).
