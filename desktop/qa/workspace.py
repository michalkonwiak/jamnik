"""Run Core against a disposable checkout with a scripted Codex executable."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from jamnik.capabilities import flags_used
from tests.agent_fakes import FAKE, FIXED, MAKEFILE, Fake, cart, worktree_of

root = Path(sys.argv[1]).resolve()
repo = root / "shop"
shutil.copytree("tests/fixtures/shop", repo)
(repo / "Makefile").write_text(MAKEFILE)
for args in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-qm", "Initial cart"]):
    subprocess.run(["git", *args], cwd=repo, check=True)

agent = root / "codex"
flags = " ".join(f for group in flags_used("codex").values() for f in group)
probe = f"""
if "--help" in sys.argv or "--version" in sys.argv or "login" in sys.argv:
    print({flags!r} if "--help" in sys.argv else "Fixture")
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
    {"output": {"approve": True, "findings": []}},
)
os.environ.update(FAKE_LOG=str(fake.log), FAKE_SCRIPT=str(fake.script))
os.execv(sys.executable, [sys.executable, "-m", "jamnik", "serve"])
