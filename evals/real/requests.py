"""Fill each real task's request with the words its author's user wrote, by a fixed rule: the
title of the issue the pull request closes, or else the pull request's title. Uses the public
GitHub API without credentials (about two requests per task; 60 an hour are allowed).

    uv run python -m evals.real.requests
"""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

TASKS = Path(__file__).parent / "tasks.json"
CLOSES = re.compile(r"\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE)


def get(url: str) -> dict[str, object]:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> None:
    tasks = json.loads(TASKS.read_text())
    for t in tasks:
        if t.get("request"):
            continue
        api = t["url"].replace("https://github.com/", "https://api.github.com/repos/")
        number = re.search(r"\(#(\d+)\)\s*$", t["subject"])
        t["request"], t["request_source"] = t["subject"], "commit subject"
        if number:
            pr = get(f"{api}/issues/{number.group(1)}")
            t["request"], t["request_source"] = str(pr["title"]), f"PR #{number.group(1)} title"
            if closed := CLOSES.search(str(pr.get("body") or "")):
                issue = get(f"{api}/issues/{closed.group(1)}")
                t["request"], t["request_source"] = str(issue["title"]), f"issue #{closed.group(1)}"
        print(f"{t['id']:20} {t['request_source']:16} {t['request'][:70]}")
        TASKS.write_text(json.dumps(tasks, indent=2) + "\n")


if __name__ == "__main__":
    main()
