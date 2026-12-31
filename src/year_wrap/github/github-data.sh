#!/bin/sh
# Save the GitHub data for a year-wrap card, using the GitHub CLI.
#
#   year-wrap github-script | sh -s -- profile [YEAR]
#   year-wrap github-script | sh -s -- repository OWNER/NAME [YEAR]
#
# YEAR is the current year unless given. The file is written to the current
# directory, and the command that makes the card from it is printed.
#
# This script only reads from GitHub, as the account `gh` is signed in to.
#
# The queries are GraphQL, whose variables are not for the shell to expand.
# shellcheck disable=SC2016
set -eu

usage() {
  cat >&2 <<'USAGE'
Save the GitHub data for a year-wrap card, using the GitHub CLI.

  year-wrap github-script | sh -s -- profile [YEAR]
  year-wrap github-script | sh -s -- repository OWNER/NAME [YEAR]
USAGE
  exit 2
}

fail() {
  echo "error: $1" >&2
  exit 1
}

profile() {
  gh api graphql \
    -f from="${year}-01-01T00:00:00Z" -f to="${last}T23:59:59Z" \
    -f merged="author:@me is:pr is:merged merged:${year}-01-01..${last}" \
    -f query='
query($from: DateTime!, $to: DateTime!, $merged: String!) {
  viewer {
    login
    name
    bio
    company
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
        repository { ...described }
        contributions { totalCount }
      }
      issueContributionsByRepository(maxRepositories: 100) {
        repository { ...described }
        contributions { totalCount }
      }
      pullRequestContributionsByRepository(maxRepositories: 100) {
        repository { ...described }
        contributions { totalCount }
      }
      pullRequestReviewContributionsByRepository(maxRepositories: 100) {
        repository { ...described }
        contributions { totalCount }
      }
    }
  }
  pullRequestsMerged: search(query: $merged, type: ISSUE) { issueCount }
}
fragment described on Repository {
  nameWithOwner
  isPrivate
  languages(first: 3, orderBy: {field: SIZE, direction: DESC}) {
    edges { size node { name } }
  }
}'
}

# The commits of the year, with the totals of the year and of the year before.
commits() {
  gh api graphql --paginate \
    -f owner="$owner" -f name="$name" \
    -f since="${year}-01-01T00:00:00Z" -f until="${last}T23:59:59Z" \
    -f merged="repo:${owner}/${name} is:pr is:merged merged:${year}-01-01..${last}" \
    -f closed="repo:${owner}/${name} is:issue is:closed closed:${year}-01-01..${last}" \
    -f mergedBefore="repo:${owner}/${name} is:pr is:merged merged:${before}-01-01..${last_before}" \
    -f closedBefore="repo:${owner}/${name} is:issue is:closed closed:${before}-01-01..${last_before}" \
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
}'
}

# Every pull request, with its reviews. GitHub cannot list those of one year
# alone, and a review of this year may be on a pull request of an earlier one.
# The accounts tell apps from people, and a review from the author's own reply.
pull_requests() {
  gh api graphql --paginate -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: 50, after: $endCursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        createdAt
        author { __typename login }
        reviews(first: 100) {
          totalCount
          nodes { submittedAt author { __typename login } }
        }
      }
    }
  }
}'
}

# The issues that changed since the start of the year, which holds every one
# that was opened in it.
issues() {
  gh api graphql --paginate -f owner="$owner" -f name="$name" \
    -f since="${year}-01-01T00:00:00Z" -f query='
query($owner: String!, $name: String!, $since: DateTime!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    issues(first: 100, after: $endCursor, filterBy: {since: $since},
           orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { createdAt author { __typename } }
    }
  }
}'
}

# Every star the repository has, with its date.
stars() {
  gh api graphql --paginate -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    stargazers(first: 100, after: $endCursor, orderBy: {field: STARRED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      edges { starredAt }
    }
  }
}'
}

# Every fork that still exists, with its date.
forks() {
  gh api graphql --paginate -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    forks(first: 100, after: $endCursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { createdAt }
    }
  }
}'
}

# The day and the author of every commit of the year before, which is how
# GitHub lets its contributors be counted.
commits_before() {
  gh api graphql --paginate -f owner="$owner" -f name="$name" \
    -f since="${before}-01-01T00:00:00Z" -f until="${before}-12-31T23:59:59Z" -f query='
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
}'
}

[ $# -ge 1 ] || usage
kind=$1
shift
case $kind in
  profile)
    [ $# -le 1 ] || usage
    ;;
  repository)
    [ $# -ge 1 ] && [ $# -le 2 ] || usage
    case $1 in
      */*/* | /* | */ | *[!A-Za-z0-9._/-]*) fail "the repository must be given as OWNER/NAME" ;;
      */*) ;;
      *) fail "the repository must be given as OWNER/NAME" ;;
    esac
    owner=${1%%/*}
    name=${1#*/}
    shift
    ;;
  *)
    usage
    ;;
esac

today=$(date -u +%Y-%m-%d)
year=${1:-${today%%-*}}
case $year in
  [0-9][0-9][0-9][0-9]) ;;
  *) fail "the year must have four digits" ;;
esac
[ "$year" -le "${today%%-*}" ] || fail "the year has not started"

# A year that is not over ends today: the days to come would count as zeros.
# The year before is compared over the same days.
if [ "$year" = "${today%%-*}" ]; then
  day=${today#*-}
else
  day=12-31
fi
before=$((year - 1))
last="${year}-${day}"
if [ "$day" = 02-29 ]; then
  last_before="${before}-02-28"
else
  last_before="${before}-${day}"
fi

command -v gh >/dev/null || fail "the GitHub CLI (gh) is not installed"
gh auth status >/dev/null 2>&1 || fail "the GitHub CLI is not signed in: run 'gh auth login'"

# The file appears only when every request has succeeded.
partial=$(mktemp)
trap 'rm -f "$partial"' EXIT

if [ "$kind" = profile ]; then
  file="github-profile-${year}.json"
  profile >"$partial"
  photo=$(gh api user --jq .avatar_url)
else
  file="github-repository-${owner}-${name}-${year}.json"
  echo "fetching: commits of ${year}" >&2
  commits >"$partial"
  echo "fetching: pull requests and reviews" >&2
  pull_requests >>"$partial"
  echo "fetching: issues" >&2
  issues >>"$partial"
  echo "fetching: stars" >&2
  stars >>"$partial"
  echo "fetching: forks" >&2
  forks >>"$partial"
  echo "fetching: commits of ${before}" >&2
  commits_before >>"$partial"
  photo=$(gh api "repos/${owner}/${name}" --jq .owner.avatar_url)
fi

mv "$partial" "$file"
trap - EXIT
echo "wrote: ${file}"
echo "next:  year-wrap github-${kind} ${file} --photo \"${photo}\""
