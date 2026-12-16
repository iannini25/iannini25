import io
import json
import os
import sys
from collections import Counter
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


def fetch_page(cursor, token):
    request = Request(
        os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql"),
        data=json.dumps({"query": QUERY, "variables": {"login": CONFIG["username"], "after": cursor}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError("; ".join(error["message"] for error in result["errors"]))
    return result["data"]["user"]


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
    calendar = contribution["contributionCalendar"]
    data = {
        "stats": {
            "Commits": contribution["totalCommitContributions"],
            "PRs": contribution["totalPullRequestContributions"],
            "Issues": contribution["totalIssueContributions"],
            "Stars": stars,
            "Repos": repo_count,
        },
        "languages": shares,
        "total": calendar["totalContributions"],
        "days": [(day["date"], day["contributionCount"])
                 for week in calendar["weeks"] for day in week["contributionDays"]],
    }
    path.write_text(json.dumps(data))


def fetch_portrait(path):
    from PIL import Image, ImageOps

    with urlopen(CONFIG["photo"], timeout=30) as response:
        source = ImageOps.exif_transpose(Image.open(io.BytesIO(response.read())))
        mini = ImageOps.fit(source.convert("L"), (40, 40), centering=(0.5, 0.33))
    gray = ImageOps.autocontrast(mini, cutoff=2)
    path.write_text(json.dumps([value if value > 12 else 0 for value in gray.getdata()]))


if __name__ == "__main__":
    mode, output = sys.argv[1:]
    {"stats": fetch_stats, "portrait": fetch_portrait}[mode](Path(output))
