import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# The `repo` and `fake` fixtures for tests that drive the headless loop.
pytest_plugins = ["tests.agent_fakes"]


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("JAMNIK_HOME", str(tmp_path / "home"))
    dest = tmp_path / "shop"
    shutil.copytree(FIXTURES / "shop", dest)
    return dest


@pytest.fixture
def shop_git(shop: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=shop, check=True, capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "Add cart discount")
    return shop
