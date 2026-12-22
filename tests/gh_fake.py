"""A fake `gh`: answers from a JSON file, logs each call with its input, and keeps what it is told
to publish. The shapes follow the fields `gh` 2.106 lists for `--json`; no test calls GitHub."""

import json
import sys
from pathlib import Path
from typing import Any

GH = r"""#!{python}
import json, sys
from pathlib import Path

home = Path({home!r})
args, stdin = sys.argv[1:], sys.stdin.read()
with (home / "gh.jsonl").open("a") as f:
    f.write(json.dumps(dict(argv=args, stdin=stdin)) + "\n")
state = json.loads((home / "gh.json").read_text())
if args[0] == "auth":
    sys.exit(0 if state["signed_in"] else 1)
if state.get("fail"):
    sys.exit(state["fail"])
if args[0] == "api":
    if args[1] == "graphql":
        threads = dict(nodes=state["threads"])
        pull = dict(pullRequest=dict(reviewThreads=threads))
        print(json.dumps(dict(data=dict(repository=pull))))
elif args[1] == "list":
    want = args[args.index("--state") + 1].upper()
    print(json.dumps([p for p in state["pulls"] if want in ("ALL", p["state"])]))
elif args[1] == "view" and "--json" in args:
    print(json.dumps(next(p for p in state["pulls"] if str(p["number"]) == args[4])))
elif args[1] == "diff":
    print(state["diff"])
elif args[1] == "create":
    given = dict(a[2:].split("=", 1) for a in args if "=" in a and a.startswith("--"))
    number = max(p["number"] for p in state["pulls"]) + 1
    new = dict(state["pulls"][0], number=number, title=given["title"], body=stdin, comments=[])
    new.update(headRefName=given["head"], baseRefName=given["base"], headRefOid=state["head"])
    new.update(statusCheckRollup=[], reviews=[], reviewDecision="", isDraft="--draft" in args)
    state["pulls"].insert(0, new)
    (home / "gh.json").write_text(json.dumps(state))
    print("https://github.com/acme/shop/pull/%d" % number)
elif args[1] == "comment":
    said = dict(author=dict(login="me"), body=stdin, createdAt="2026-12-22T12:00:00Z")
    next(p for p in state["pulls"] if str(p["number"]) == args[4])["comments"].append(said)
    (home / "gh.json").write_text(json.dumps(state))
"""


def check(name: str, conclusion: str | None) -> dict[str, Any]:
    return {
        "__typename": "CheckRun",
        "name": name,
        "workflowName": "ci",
        "status": "COMPLETED" if conclusion else "IN_PROGRESS",
        "conclusion": conclusion or "",
        "detailsUrl": f"https://github.com/acme/shop/actions/{name}",
    }


def pull(**over: Any) -> dict[str, Any]:
    return {
        "number": 7,
        "title": "Cap discounts at 100%",
        "author": {"login": "ada"},
        "headRefName": "cap-discounts",
        "baseRefName": "main",
        "state": "OPEN",
        "isDraft": False,
        "updatedAt": "2026-12-22T10:00:00Z",
        "reviewDecision": "CHANGES_REQUESTED",
        "statusCheckRollup": [check("test", "SUCCESS"), check("lint", "FAILURE")],
        "body": "Discounts above 100% made the total negative.",
        "url": "https://github.com/acme/shop/pull/7",
        "headRefOid": "0" * 40,
        "isCrossRepository": False,
        "additions": 4,
        "deletions": 1,
        "changedFiles": 1,
        "comments": [
            {"author": {"login": "bo"}, "body": "Nice.", "createdAt": "2026-12-22T10:30:00Z"}
        ],
        "reviews": [
            {
                "author": {"login": "bo"},
                "state": "CHANGES_REQUESTED",
                "body": "One question about negatives.",
                "submittedAt": "2026-12-22T10:40:00Z",
            }
        ],
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "BLOCKED",
        **over,
    }


THREAD = {
    "isResolved": False,
    "isOutdated": False,
    "path": "src/shop/cart.py",
    "line": 3,
    "comments": {
        "nodes": [
            {
                "databaseId": 991,
                "body": "What about a negative percent?",
                "createdAt": "2026-12-22T10:41:00Z",
                "author": {"login": "bo"},
            }
        ]
    },
}
DIFF = """diff --git a/src/shop/cart.py b/src/shop/cart.py
index 1..2 100644
--- a/src/shop/cart.py
+++ b/src/shop/cart.py
@@ -1,2 +1,3 @@
 def apply_discount(total_cents: int, percent: int) -> int:
+    percent = min(percent, 100)
     return total_cents
diff --git a/.env b/.env
index 1..2 100644
--- a/.env
+++ b/.env
@@ -1 +1 @@
-A=1
+PASSWORD=hunter2"""


class FakeGh:
    def __init__(self, bin_dir: Path) -> None:
        self.dir = bin_dir
        exe = bin_dir / "gh"
        exe.write_text(GH.format(python=sys.executable, home=str(bin_dir)))
        exe.chmod(0o755)
        self.state: dict[str, Any] = {
            "signed_in": True,
            "pulls": [pull()],
            "threads": [THREAD],
            "diff": DIFF,
            "head": "0" * 40,
        }
        self.save()

    def save(self, **over: Any) -> None:
        self.state |= over
        (self.dir / "gh.json").write_text(json.dumps(self.state))

    @property
    def calls(self) -> list[dict[str, Any]]:
        log = self.dir / "gh.jsonl"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    @property
    def published(self) -> list[dict[str, Any]]:
        """Every call that writes to the service."""
        return [
            c for c in self.calls if c["argv"][1] in ("create", "comment") or "POST" in c["argv"]
        ]
