"""Run Core against a disposable checkout with a scripted Codex executable. With `--build`, only
make the checkout and list it as a project, for `native.py`, where the app starts its own Core."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from jamnik import trust
from jamnik.capabilities import flags_used
from jamnik.repo import scan
from jamnik.store import add_project
from tests.agent_fakes import BROKEN, FAKE, FIXED, MAKEFILE, Fake, cart, worktree_of
from tests.gh_fake import FakeGh, pull

root = Path(sys.argv[1]).resolve()
repo = root / "shop"
shutil.copytree("tests/fixtures/shop", repo)
(repo / "Makefile").write_text(MAKEFILE)
for args in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-qm", "Initial cart"]):
    subprocess.run(["git", *args], cwd=repo, check=True)

# A remote on disk, so the push in the test publishes nothing.
remote = root / "remote.git"
subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
for args in (["remote", "add", "origin", str(remote)], ["push", "-q", "-u", "origin", "main"]):
    subprocess.run(["git", *args], cwd=repo, check=True)

subprocess.run(["git", "init", "-q", "-b", "main", str(root / "notes")], check=True)
(root / "notes" / "README.md").write_text("# Notes\n")

ANSWER = """**Mostly yes.** The total is right for ordinary carts, and wrong in two cases.

## What goes wrong

1. A discount above 100% makes the total negative (`src/shop/cart.py:4`).
2. A quantity of 0 stays in the cart.

| Case | Today | Expected |
| --- | --- | --- |
| 120% discount | -400 | rejected |
| quantity 0 | kept | removed |

## What I would do

- Reject a percent outside 0 to 100 in `apply_discount`.
- Drop the item when its quantity reaches 0.

```python
if not 0 <= percent <= 100:
    raise ValueError("percent must be between 0 and 100")
```
"""


def ran(command: str, output: str, code: int = 0) -> dict[str, object]:
    """One command as `codex exec --json` reports it."""
    item = {"type": "command_execution", "command": command, "aggregated_output": output}
    return {"type": "item.completed", "item": item | {"exit_code": code, "status": "completed"}}


CART = (repo / "src/shop/cart.py").read_text()
READING = [
    ran("rg -n discount src", "src/shop/cart.py:4: def apply_discount\n"),
    ran("cat src/shop/cart.py", CART * 20),
    ran("cat src/shop/cart.py", CART * 20),
    ran("cat .env", "cat: .env: Operation not permitted", 1),
]
agent = root / "codex"
flags = " ".join(f for group in flags_used("codex").values() for f in group)
effort = [{"reasoningEffort": e, "description": d} for e, d in (("low", "Quick"), ("high", "Slow"))]
models = [
    {
        "model": f"gpt-fixture-{size}",
        "displayName": f"GPT Fixture {size.title()}",
        "description": f"The {size} model.",
        "isDefault": size == "large",
        "supportedReasoningEfforts": effort,
    }
    for size in ("large", "small")
]
windows = {
    "planType": "plus",
    "primary": {"usedPercent": 6, "windowDurationMins": 300, "resetsAt": time.time() + 9000},
    "secondary": {"usedPercent": 91, "windowDurationMins": 10080, "resetsAt": time.time() + 200000},
}
answers = {
    "initialize": {},
    "model/list": {"data": models},
    "account/rateLimits/read": {"rateLimits": windows},
}
probe = f"""
if "app-server" in sys.argv:
    for line in sys.stdin:
        m = json.loads(line)
        if "id" in m:
            print(json.dumps(dict(id=m["id"], result={answers!r}[m["method"]])), flush=True)
    sys.exit(0)
if "--help" in sys.argv or "--version" in sys.argv or "login" in sys.argv:
    print({flags!r} if "--help" in sys.argv else "Logged in using Fixture")
    sys.exit(0)
"""
agent.write_text(
    FAKE.format(python=sys.executable).replace("if sys.argv[1:2]", probe + "if sys.argv[1:2]", 1)
)
agent.chmod(0o700)
fake = Fake(root)
retry_tree = Path(worktree_of(repo)).with_name("shop-2")
costly = cart(str(retry_tree.with_name("shop-6")))
fake.steps(
    {"fail": "ERROR: You've hit your usage limit. Try again later."},
    {"sleep": 30},
    {"write": {cart(str(retry_tree)): FIXED}, "message": "Updated cart.py."},
    {
        "output": {
            "approve": False,
            "findings": [
                {"file": "src/shop/cart.py", "problem": "A negative percent raises the total."}
            ],
        }
    },
    {
        "message": ANSWER,
        "stream": READING,
        "usage": {"cached_input_tokens": 60_000},
        "tokens": 80_000,
    },
    {
        "message": "Yes. `subtotal_cents` never checks the sign.",
        "tokens": 90_000,
        "stream": [
            ran("cat src/shop/orders.py", "x" * 900),
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": "Looking at how the subtotal is built."},
            },
        ],
        "hang": 2,
    },
    {"message": "Both files already do that, so I changed nothing."},
    {"write": {costly: BROKEN}, "message": "Not done yet.", "tokens": 2_100_000},
    {"write": {costly: FIXED + "# capped\n"}, "message": "Capped the discount."},
)
if "talk" in sys.argv:  # a conversation around one change, for the part of that name
    first, second = (cart(str(retry_tree.with_name(f"shop-{n}"))) for n in (1, 2))
    fake.steps(
        {"write": {first: BROKEN + "# x\n"}, "message": "I changed `src/shop/cart.py:1`."},
        {"message": "The percent was never checked."},
        {"write": {first: FIXED}, "message": "Now the limit holds."},
        {"message": "It is in `src/shop/cart.py`."},
        {"write": {second: BROKEN + "# y\n"}, "message": "Done."},
    )
    skill = repo / ".agents/skills/release-notes/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: release-notes\ndescription: Writes release notes\n---\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "Add a skill"], cwd=repo, check=True)
    trust.grant(scan(repo))
FakeGh(root).save(
    signed_in=False,
    pulls=[pull(headRefName="discount-limit"), pull(number=5, title="Old", state="MERGED")],
)
if "--build" in sys.argv:
    add_project(repo)
    sys.exit()
os.environ.update(FAKE_LOG=str(fake.log), FAKE_SCRIPT=str(fake.script))
os.execv(sys.executable, [sys.executable, "-m", "jamnik", "serve"])
