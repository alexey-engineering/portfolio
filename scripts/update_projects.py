"""Rebuild the project list in index.html from the public GitHub API.

Only three marked areas are written: the cards, their filter buttons and the project
count. If anything else in the page would change, the script stops without saving.

A repository gets a card when it is public, is not a fork or archived, is not in
"hide" (projects.json), and has either an entry in projects.json or a description
on GitHub. An entry in projects.json wins over what GitHub says, field by field.

Categories are GitHub topics: "health" and "society" (projects.json), or any topic
that starts with "category-". "category-finance" adds a Finance filter by itself.
Uses only the standard library.
"""
import html
import json
import os
import re
import sys
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"sql": "SQL", "sqlite": "SQLite", "duckdb": "DuckDB", "dbt": "dbt", "postgresql": "PostgreSQL",
         "pytorch": "PyTorch", "numpy": "NumPy", "nlp": "NLP", "ai": "AI", "llm": "LLM", "fastapi": "FastAPI",
         "power-bi": "Power BI", "scikit-learn": "scikit-learn", "jupyter notebook": "Jupyter"}


def fetch(path):
    request = urllib.request.Request("https://api.github.com/users/" + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "portfolio-updater"})
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_repos(user):
    repos, page = [], 1
    while True:
        batch = fetch(f"{user}/repos?per_page=100&page={page}")
        repos += batch
        if len(batch) < 100:
            return repos
        page += 1


def pretty(word):
    return NAMES.get(word.lower()) or (word if word != word.lower() else word.replace("-", " ").capitalize())


def build(repo, saved, categories):
    topics = repo.get("topics") or []
    # long descriptions are cut at a word and end in "…" so every card keeps the same shape
    description = textwrap.shorten(saved.get("description") or repo["description"], 160, placeholder="…")
    title = saved.get("title") or re.sub(
        r"(?<= )(A|An|And|For|In|Of|On|Or|The|To)(?= )", lambda m: m[0].lower(),
        re.sub(r"[-_]+", " ", repo["name"]).title())
    number = re.search(r"[+-]?\d[\d.,]*\s?(?:%|×|[KMB]\b)", description)
    tags = [pretty(t) for t in topics if t not in categories]
    if repo.get("language") and repo["language"] not in ("HTML", "CSS"):
        tags.insert(0, pretty(repo["language"]))
    return {
        "title": title,
        "figure": saved.get("figure") or (number.group().replace(" ", "") if number
                                          else "".join(w[0] for w in title.split()[:3]).upper()),
        "type": saved.get("type") or next((t for t in topics if t in categories), "other"),
        "description": description,
        "tags": saved.get("tags") or list(dict.fromkeys(tags))[:4],
        "url": repo["html_url"],
    }


def card(p):
    e = {k: html.escape(v) for k, v in p.items() if k != "tags"}
    tags = "".join(f"<span>{html.escape(t)}</span>" for t in p["tags"])
    return f'''          <article class="card box" data-type="{e["type"]}">
            <div class="thumb" aria-hidden="true">{e["figure"]}</div>
            <div class="body">
              <h3>{e["title"]}</h3>
              <p>{e["description"]}</p>
              <div class="tags">{tags}</div>
              <a class="go" href="{e["url"]}" aria-label="View project: {e["title"]}">View project</a>
            </div>
          </article>
'''


def fill(page, name, content):
    pattern = re.compile(rf"(<!-- {name}:start -->).*?([ ]*<!-- {name}:end -->)", re.S)
    page, found = pattern.subn(lambda m: m[1] + content + m[2], page)
    if found != 1:
        sys.exit(f"index.html needs exactly one pair of '{name}' markers, found {found}")
    return page


def outside(page):
    """The page without the marked areas, to prove that nothing else changed."""
    return re.sub(r"<!-- (filters|projects|count):start -->.*?<!-- \1:end -->", r"[\1]", page, flags=re.S)


def main():
    config = json.loads((ROOT / "projects.json").read_text(encoding="utf-8"))
    categories, saved, hidden = config["categories"], config["projects"], set(config["hide"])
    projects = []
    for repo in sorted(fetch_repos(config["user"]), key=lambda r: r["created_at"], reverse=True):
        if repo["private"] or repo["fork"] or repo["archived"] or repo["name"] in hidden:
            continue
        entry = saved.get(repo["name"], {})
        if not entry.get("description") and not (repo["description"] or "").strip():
            print(f"skipped {repo['name']}: add a description on GitHub to show it")
            continue
        topics = repo.get("topics") or []
        for name in [t.removeprefix("category-") for t in topics if t.startswith("category-")]:
            categories.setdefault(name, pretty(name))
        repo["topics"] = [t.removeprefix("category-") for t in topics]
        projects.append(build(repo, entry, categories))
    if not projects:
        sys.exit("GitHub returned no projects, index.html was left as it was")

    used = {p["type"] for p in projects}
    buttons = [("all", "All")] + [(k, v) for k, v in categories.items() if k in used]
    filters = "".join(
        f'          <button type="button" data-f="{html.escape(k)}" aria-pressed="{str(k == "all").lower()}">'
        f'{html.escape(v)}</button>\n' for k, v in buttons)

    path = ROOT / "index.html"
    original = path.read_text(encoding="utf-8")
    page = fill(original, "filters", "\n" + filters)
    page = fill(page, "projects", "\n" + "".join(map(card, projects)))
    page = fill(page, "count", str(len(projects)))
    if outside(page) != outside(original):
        sys.exit("something outside the project list would change, index.html was left as it was")
    path.write_text(page, encoding="utf-8")
    print(f"{len(projects)} projects written")


if __name__ == "__main__":
    main()
