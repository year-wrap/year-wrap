#!/bin/sh
# Save the GitHub data for a year-wrap card, using the GitHub CLI.
#
#   year-wrap github-script | sh -s -- profile [YEAR]
#   year-wrap github-script | sh -s -- repository OWNER/NAME [YEAR]
#   year-wrap github-script | sh -s -- organization NAME [YEAR [REPOSITORY...]]
#
# YEAR is the current year unless given. An organization is read whole unless
# some of its repositories are named. The file is written to the current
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
  year-wrap github-script | sh -s -- organization NAME [YEAR [REPOSITORY...]]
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
# The arguments are options of gh: -F per=5 asks for five commits at a time.
commits() {
  gh api graphql --paginate "$@" \
    -f owner="$owner" -f name="$name" \
    -f since="${year}-01-01T00:00:00Z" -f until="${last}T23:59:59Z" \
    -f merged="repo:${owner}/${name} is:pr is:merged merged:${year}-01-01..${last}" \
    -f closed="repo:${owner}/${name} is:issue is:closed closed:${year}-01-01..${last}" \
    -f mergedBefore="repo:${owner}/${name} is:pr is:merged merged:${before}-01-01..${last_before}" \
    -f closedBefore="repo:${owner}/${name} is:issue is:closed closed:${before}-01-01..${last_before}" \
    -f query='
query($owner: String!, $name: String!, $since: GitTimestamp!, $until: GitTimestamp!,
      $merged: String!, $closed: String!, $mergedBefore: String!, $closedBefore: String!,
      $endCursor: String, $per: Int = 100) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    description
    isPrivate
    isArchived
    createdAt
    stargazerCount
    forkCount
    languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
      edges { size node { name } }
    }
    releases(first: 100, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { publishedAt isDraft }
    }
    defaultBranchRef { target { ... on Commit {
      history(first: $per, since: $since, until: $until, after: $endCursor) {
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
# The arguments are options of gh, as for the stars and the forks: --paginate
# for every page.
pull_requests() {
  gh api graphql "$@" -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String,
      $order: IssueOrderField = CREATED_AT) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequests(first: 50, after: $endCursor, orderBy: {field: $order, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        createdAt
        updatedAt
        state
        mergedAt
        closedAt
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
    nameWithOwner
    issues(first: 100, after: $endCursor, filterBy: {since: $since},
           orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { createdAt state closedAt author { __typename } }
    }
  }
}'
}

# Every star the repository has, with its date.
stars() {
  gh api graphql "$@" -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    stargazers(first: 100, after: $endCursor, orderBy: {field: STARRED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      edges { starredAt }
    }
  }
}'
}

# Every fork that still exists, with its date.
forks() {
  gh api graphql "$@" -f owner="$owner" -f name="$name" -f query='
query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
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
    nameWithOwner
    defaultBranchRef { target { ... on Commit {
      history(first: 100, since: $since, until: $until, after: $endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes { committedDate author { user { login } } }
      }
    } } }
  }
}'
}

# The organization as its page on GitHub describes it.
organization() {
  gh api graphql -f login="$owner" -f query='
query($login: String!) {
  organization(login: $login) {
    login
    name
    description
    createdAt
    repositories(isFork: false, privacy: PUBLIC) { totalCount }
  }
}'
}

# The public repositories of the organization, one on a line: the name, the day it was
# made, and the latest push, change to a pull request, change to an issue, star
# and fork, with a hyphen for none. That tells what to ask of each. Forks are
# left out: their commits are those of the repositories they were made from.
# So is every repository that is not public, whatever this account can see:
# the card of an organization shows what anyone can.
repositories() {
  gh api graphql --paginate -f login="$owner" -f query='
query($login: String!, $endCursor: String) {
  organization(login: $login) {
    repositories(first: 50, after: $endCursor, isFork: false, privacy: PUBLIC,
                 orderBy: {field: NAME, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        createdAt
        pushedAt
        pullRequests(first: 1, orderBy: {field: UPDATED_AT, direction: DESC}) {
          nodes { updatedAt }
        }
        issues(first: 1, orderBy: {field: UPDATED_AT, direction: DESC}) {
          nodes { updatedAt }
        }
        stargazers(first: 1, orderBy: {field: STARRED_AT, direction: DESC}) {
          edges { starredAt }
        }
        forks(first: 1, orderBy: {field: CREATED_AT, direction: DESC}) {
          nodes { createdAt }
        }
      }
    }
  }
}' --jq '.data.organization.repositories.nodes[]
    | [.name, .createdAt, .pushedAt, .pullRequests.nodes[0].updatedAt,
       .issues.nodes[0].updatedAt, .stargazers.edges[0].starredAt, .forks.nodes[0].createdAt]
    | map(. // "-") | join(" ")'
}

# Whether a moment is there, and not before a day.
since() {
  [ "$1" != - ] && ! expr "$1" \< "$2" >/dev/null
}

# Wait when few requests are left of those GitHub allows in an hour. Asking how
# many are left takes none of them.
breathe() {
  left=$(gh api rate_limit --jq '.resources.graphql | "\(.remaining) \(.reset)"') || return 0
  if [ "${left% *}" -lt 300 ]; then
    pause=$((${left#* } - $(date +%s) + 5))
    [ "$pause" -gt 0 ] || pause=5
    echo "waiting: ${pause} seconds, until GitHub allows more requests" >&2
    sleep "$pause"
  fi
}

# Everything about one repository, and only the lists that have something of
# the year in them.
answers() {
  : >"$into"
  # GitHub gives up on a page of commits that changed very many lines: such a
  # repository is asked again for a few commits at a time.
  if ! commits >>"$into"; then
    echo "retrying: ${owner}/${name}, with fewer commits at a time" >&2
    : >"$into"
    commits -F per=5 >>"$into" || return 1
  fi
  # A pull request that was opened or reviewed in the year changed in it.
  if since "$pulled" "$first"; then
    recent pull_requests pullRequests '.nodes[-1].updatedAt' "$first" -f order=UPDATED_AT ||
      return 1
  fi
  if since "$reported" "$first"; then
    issues >>"$into" || return 1
  fi
  # The stars and the forks are read a year further back, to compare with.
  if since "$starred" "$earliest"; then
    recent stars stargazers '.edges[-1].starredAt' "$earliest" || return 1
  fi
  if since "$forked" "$earliest"; then
    recent forks forks '.nodes[-1].createdAt' "$earliest" || return 1
  fi
  if since "$pushed" "$earliest"; then
    commits_before >>"$into" || return 1
  fi
}

# The pages of a list that is sorted latest first, down to a day: an
# organization has too many repositories to read each of them back to its
# first day. The arguments are the function that asks, the list in its answer,
# where the last entry of a page has its date, the day to stop at, and options
# of gh.
recent() {
  ask=$1
  list=$2
  dated=$3
  down=$4
  shift 4
  cursor=
  while :; do
    # The first line tells whether to go on, and the second is the answer.
    "$ask" "$@" ${cursor:+-f} ${cursor:+"endCursor=${cursor}"} --jq "
      (.data.repository.${list}
       | [.pageInfo.hasNextPage, .pageInfo.endCursor, ${dated}]
       | map(tostring) | join(\" \")),
      tojson" >"$page" || return 1
    IFS=' ' read -r more cursor oldest <"$page"
    sed 1d "$page" >>"$into"
    [ "$more" = true ] || break
    if expr "$oldest" \< "$down" >/dev/null; then
      break
    fi
  done
}

[ $# -ge 1 ] || usage
kind=$1
shift
case $kind in
  profile)
    [ $# -le 1 ] || usage
    ;;
  organization)
    [ $# -ge 1 ] || usage
    case $1 in
      "" | *[!A-Za-z0-9-]*) fail "the organization must be given by its name on GitHub" ;;
    esac
    owner=$1
    shift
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
# What follows the year names the repositories of an organization to read.
[ $# -eq 0 ] || shift
for chosen in "$@"; do
  case $chosen in
    "" | *[!A-Za-z0-9._-]*) fail "a repository of the organization must be given by its name alone" ;;
  esac
done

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
page=$(mktemp)
trap 'rm -f "$partial" "$page"' EXIT

if [ "$kind" = profile ]; then
  file="github-profile-${year}.json"
  profile >"$partial"
  photo=$(gh api user --jq .avatar_url) || photo=
elif [ "$kind" = organization ]; then
  file="github-organization-${owner}-${year}.json"
  first="${year}-01-01"
  earliest="${before}-01-01"
  # What is fetched about each repository is kept here until the file is whole,
  # so that a run that was stopped goes on where it was.
  kept="github-organization-${owner}-${year}.partial"
  mkdir -p "$kept"
  into="${kept}/.fetching"
  listed="${kept}/.repositories"
  : >"$listed"
  if [ $# -gt 0 ]; then
    # Of a repository that was named, every list is asked for.
    for chosen in "$@"; do
      [ "$(gh api "repos/${owner}/${chosen}" --jq .private)" = false ] ||
        fail "${owner}/${chosen} is not a public repository"
      echo "$chosen $last $last $last $last $last" >>"$listed"
    done
  else
    echo "fetching: the repositories of ${owner}" >&2
    repositories >"$page"
    # A repository counts when anything happened in it in the year or in the
    # year before, or it was made in them: one that has gone quiet since still
    # has its part in the figures the year is compared with.
    while read -r name made pushed pulled reported starred forked; do
      # Made after the period.
      since "$made" "${last}T24" && continue
      for moment in "$made" "$pushed" "$pulled" "$reported" "$starred" "$forked"; do
        if since "$moment" "$earliest"; then
          echo "$name $pushed $pulled $reported $starred $forked" >>"$listed"
          break
        fi
      done
    done <"$page"
  fi
  count=$(wc -l <"$listed" | tr -d ' ')
  [ "$count" -gt 0 ] || fail "nothing happened in the repositories of the organization since ${before}"
  number=0
  while read -r name pushed pulled reported starred forked <&3; do
    number=$((number + 1))
    [ -f "${kept}/${name}.json" ] && continue
    echo "fetching: ${owner}/${name} (${number} of ${count})" >&2
    breathe
    attempt=1
    until answers; do
      [ "$attempt" -lt 5 ] || fail "GitHub did not answer about ${owner}/${name}: run the command again to go on from here"
      attempt=$((attempt + 1))
      echo "retrying: ${owner}/${name}, in a minute" >&2
      sleep 60
      breathe
    done
    mv "$into" "${kept}/${name}.json"
  done 3<"$listed"
  organization >"$partial"
  # How far back the lists reach, which GitHub does not write in its answers.
  printf '{"data":{"fetched":{"since":"%s","until":"%s"}}}\n' "$earliest" "$last" >>"$partial"
  while read -r name rest; do
    cat "${kept}/${name}.json" >>"$partial"
  done <"$listed"
  photo=$(gh api "orgs/${owner}" --jq .avatar_url) || photo=
else
  file="github-repository-${owner}-${name}-${year}.json"
  echo "fetching: commits of ${year}" >&2
  commits >"$partial"
  echo "fetching: pull requests and reviews" >&2
  pull_requests --paginate >>"$partial"
  echo "fetching: issues" >&2
  issues >>"$partial"
  echo "fetching: stars" >&2
  stars --paginate >>"$partial"
  echo "fetching: forks" >&2
  forks --paginate >>"$partial"
  echo "fetching: commits of ${before}" >&2
  commits_before >>"$partial"
  # The last day that was asked for, which GitHub does not write in its answers.
  printf '{"data":{"fetched":{"until":"%s"}}}\n' "$last" >>"$partial"
  photo=$(gh api "repos/${owner}/${name}" --jq .owner.avatar_url) || photo=
fi

# The picture is only a suggestion: the file is whole without it.
rm -f "$page"
mv "$partial" "$file"
trap - EXIT
# What was kept to go on from is dropped only once the file is in its place.
[ -z "${kept:-}" ] || rm -rf "$kept"
echo "wrote: ${file}"
if [ -n "$photo" ]; then
  echo "next:  year-wrap github-${kind} ${file} --photo \"${photo}\""
else
  echo "next:  year-wrap github-${kind} ${file}"
fi
