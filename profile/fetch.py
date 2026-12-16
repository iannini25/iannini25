import json
import os
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text())
QUERY = """
query ($login: String!, $after: String) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 50, after: $after, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first: 30, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


COMMIT_QUERY = """
query ($login: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $start, to: $end) {
      totalCommitContributions
      commitContributionsByRepository(maxRepositories: 100) {
        contributions(first: 32) {
          nodes { occurredAt commitCount }
        }
      }
    }
  }
}
"""


def graphql(query, variables, token):
    request = Request(
        os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql"),
        data=json.dumps({"query": query, "variables": {"login": CONFIG["username"], **variables}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError("; ".join(error["message"] for error in result["errors"]))
    return result["data"]["user"]


def fetch_page(cursor, token):
    return graphql(QUERY, {"after": cursor}, token)


def daily_commits(first_day, last_day, token):
    counts = Counter()
    start = first_day
    while start <= last_day:
        end = min(start + timedelta(days=29), last_day)
        variables = {"start": f"{start}T00:00:00Z", "end": f"{end}T23:59:59Z"}
        activity = graphql(COMMIT_QUERY, variables, token)["contributionsCollection"]
        observed = 0
        for repository in activity["commitContributionsByRepository"]:
            for event in repository["contributions"]["nodes"]:
                counts[event["occurredAt"][:10]] += event["commitCount"]
                observed += event["commitCount"]
        if observed != activity["totalCommitContributions"]:
            raise RuntimeError(f"GitHub returned incomplete daily commit data for {start} to {end}")
        start = end + timedelta(days=1)
    return [((first_day + timedelta(days=i)).isoformat(),
             counts[(first_day + timedelta(days=i)).isoformat()])
            for i in range((last_day - first_day).days + 1)]


def fetch_stats(path):
    public_token = os.environ["GITHUB_TOKEN"]
    private_token = os.environ.get("PROFILE_STATS_READ_TOKEN")
    token = private_token or public_token
    user = fetch_page(None, token)
    repos = user["repositories"]
    repo_count = repos["totalCount"]
    languages = Counter()
    stars = 0
    while True:
        for repo in repos["nodes"]:
            stars += repo["stargazerCount"]
            for edge in repo["languages"]["edges"]:
                languages[edge["node"]["name"]] += edge["size"]
        page = repos["pageInfo"]
        if not page["hasNextPage"]:
            break
        repos = fetch_page(page["endCursor"], token)["repositories"]

    ranked = languages.most_common()
    top = ranked[:5]
    other = sum(size for _, size in ranked[5:])
    if other:
        top.append(("Other", other))
    total_size = languages.total()
    shares = []
    consumed, rounded = 0, 0
    for language, size in top:
        consumed += size
        cumulative = round(100 * consumed / total_size)
        if cumulative > rounded:
            shares.append((language, cumulative - rounded))
        rounded = cumulative

    contribution = user["contributionsCollection"]
    calendar = contribution["contributionCalendar"]
    calendar_dates = [date.fromisoformat(day["date"])
                      for week in calendar["weeks"] for day in week["contributionDays"]]
    days = daily_commits(max(min(calendar_dates), max(calendar_dates) - timedelta(days=364)),
                         max(calendar_dates), token)
    data = {
        "stats": {
            "Commits": sum(count for _, count in days),
            "PRs": contribution["totalPullRequestContributions"],
            "Issues": contribution["totalIssueContributions"],
            "Stars": stars,
            "Repos": repo_count,
        },
        "languages": shares,
        "total": sum(count for _, count in days),
        "days": days,
        "commit_scope": "Visible public + authorized private" if private_token else "Public commit activity",
    }
    path.write_text(json.dumps(data))


if __name__ == "__main__":
    fetch_stats(Path(sys.argv[1]))
