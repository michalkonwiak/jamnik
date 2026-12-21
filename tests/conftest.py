import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from jamnik import trust
from jamnik.repo import scan
from tests.protocol_client import Client

FIXTURES = Path(__file__).parent / "fixtures"

# The `repo` and `fake` fixtures for tests that drive the headless loop.
pytest_plugins = ["tests.agent_fakes"]


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reads or writes the real JAMNIK store under ~/.local/state."""
    monkeypatch.setenv("JAMNIK_HOME", str(tmp_path / "home"))


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("JAMNIK_HOME", str(tmp_path / "home"))
    dest = tmp_path / "shop"
    shutil.copytree(FIXTURES / "shop", dest)
    trust.grant(scan(dest))  # the user's own test repository; trust tests revoke it
    return dest


@pytest.fixture
def shop_git(shop: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=shop, check=True, capture_output=True)

    git("init", "-q")
    git("add", "-A")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "Add cart discount")
    return shop


@pytest.fixture
def client() -> Iterator[Client]:
    c = Client()
    yield c
    c.server.close()
