"""Run Core against a disposable checkout with a scripted Codex executable."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from jamnik.capabilities import flags_used
from tests.agent_fakes import FAKE, FIXED, MAKEFILE, Fake, cart, worktree_of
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
agent.write_text(FAKE.format(python=sys.executable).replace("log = Path", probe + "log = Path"))
agent.chmod(0o700)
fake = Fake(root)
retry_tree = Path(worktree_of(repo)).with_name("shop-2")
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
)
FakeGh(root).save(
    signed_in=False,
    pulls=[pull(headRefName="discount-limit"), pull(number=5, title="Old", state="MERGED")],
)
os.environ.update(FAKE_LOG=str(fake.log), FAKE_SCRIPT=str(fake.script))
os.execv(sys.executable, [sys.executable, "-m", "jamnik", "serve"])
