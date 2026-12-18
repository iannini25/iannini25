import json
import os
import re
import sys
from collections import Counter
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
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


class ContributionCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.active_tooltip = None
        self.reading_total = False
        self.total_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-date" in attrs and "data-level" in attrs:
            self.cells[attrs["id"]] = (attrs["data-date"], int(attrs["data-level"]))
        elif tag == "tool-tip" and attrs.get("for") in self.cells:
            self.active_tooltip = attrs["for"]
        elif tag == "h2" and attrs.get("id") == "js-contribution-activity-description":
            self.reading_total = True

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.active_tooltip = None
        elif tag == "h2":
            self.reading_total = False

    def handle_data(self, data):
        if self.reading_total:
            self.total_text.append(data)
        if self.active_tooltip:
            match = re.match(r"\s*(No|[\d,]+) contributions? on ", data)
            if match:
                value = match[1]
                self.counts[self.active_tooltip] = 0 if value == "No" else int(value.replace(",", ""))


def parse_public_calendar(html):
    parser = ContributionCalendar()
    parser.feed(html)
    parser.close()
    expected = re.search(r"([\d,]+)\s+contributions?\s+in the last year", " ".join(parser.total_text))
    if not expected or parser.cells.keys() != parser.counts.keys():
        raise RuntimeError("GitHub's public contribution calendar is incomplete")
    days = sorted((day, parser.counts[key], level) for key, (day, level) in parser.cells.items())
    total = int(expected[1].replace(",", ""))
    dates = [date.fromisoformat(day) for day, _, _ in days]
    if (not 365 <= len(dates) <= 373
            or any(right - left != timedelta(days=1) for left, right in zip(dates, dates[1:]))
            or any(not 0 <= level <= 4 for _, _, level in days)
            or sum(count for _, count, _ in days) != total):
        raise RuntimeError("GitHub's public contribution calendar failed validation")
    return {"total": total, "days": days}


def public_calendar(login):
    url = f"https://github.com/users/{quote(login, safe='')}/contributions"
    request = Request(url, headers={"Accept-Language": "en-US"})
    with urlopen(request, timeout=30) as response:
        return parse_public_calendar(response.read().decode("utf-8"))


def fetch_stats(path):
    token = os.environ["GITHUB_TOKEN"]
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
    data = {
        "stats": {
            "Commits": contribution["totalCommitContributions"],
            "PRs": contribution["totalPullRequestContributions"],
            "Issues": contribution["totalIssueContributions"],
            "Stars": stars,
            "Repos": repo_count,
        },
        "languages": shares,
        "calendar": public_calendar(CONFIG["username"]),
    }
    path.write_text(json.dumps(data))


if __name__ == "__main__":
    fetch_stats(Path(sys.argv[1]))
