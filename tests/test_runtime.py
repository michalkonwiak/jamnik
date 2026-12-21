"""The Core protocol (`jamnik serve`) as the desktop app sees it: JSON lines in, JSON lines out."""

import io
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from jamnik import runtime
from tests.agent_fakes import FIXED, Fake, cart, worktree_of

PROTOCOL_TS = Path(__file__).parents[1] / "desktop" / "src" / "core" / "protocol.ts"


class Client:
    """Drives a Server in-process the way the desktop shell does over stdio."""

    def __init__(self, poll: float = 0.05) -> None:
        self.out = io.StringIO()
        self.server = runtime.Server(self.out, poll=poll)
        self.next_id = 0

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def send(self, raw: str) -> dict[str, Any]:
        self.server.handle(raw)
        return self.lines()[-1]

    def reply(self, method: str, **params: Any) -> dict[str, Any]:
        self.next_id += 1
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.server.handle(json.dumps(request))
        return next(m for m in self.lines() if m.get("id") == self.next_id)

    def call(self, method: str, **params: Any) -> Any:
        reply = self.reply(method, **params)
        assert "error" not in reply, reply
        return reply["result"]

    def events(self) -> list[dict[str, Any]]:
        return [m["params"] for m in self.lines() if m.get("method") == "run.event"]

    def wait(self, check: Any, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.05)
        raise AssertionError(f"timed out; output so far:\n{self.out.getvalue()[-2000:]}")


@pytest.fixture
def client() -> Iterator[Client]:
    c = Client()
    yield c
    c.server.close()


def test_initialize_states_the_protocol_version(client: Client) -> None:
    result = client.call("initialize")
    assert result["protocol"] == runtime.PROTOCOL
    assert "runs.start" in result["methods"]


def test_malformed_requests_get_json_rpc_errors(client: Client) -> None:
    assert client.send("not json")["error"]["code"] == -32700
    unknown = client.send('{"jsonrpc": "2.0", "id": 1, "method": "nope"}')
    assert unknown["error"]["code"] == -32601
    bad = client.send('{"jsonrpc": "2.0", "id": 2, "method": "compile", "params": {}}')
    assert bad["error"]["code"] == -32602


def test_compile_returns_the_spec_and_records_it(client: Client, shop: Path) -> None:
    result = client.call("compile", repo=str(shop), request="fix discount rounding in cart")

    assert result["spec"]["kind"] == "bugfix"
    assert result["compile_id"] > 0
    assert "src/shop/cart.py" in result["prompt"]
    assert result["tokens"] > 0
    assert result["ready"] is True


def test_projects_are_remembered_once(client: Client, shop_git: Path) -> None:
    shop = shop_git
    client.call("projects.add", repo=str(shop))
    client.call("projects.add", repo=str(shop / "src"))

    projects = client.call("projects.list")

    assert [p["root"] for p in projects] == [str(shop.resolve())]
    client.call("projects.remove", repo=str(shop))
    assert client.call("projects.list") == []


def test_a_started_run_streams_its_phases_until_it_is_verified(
    client: Client, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")

    started = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )

    run_id = started["run_id"]
    client.wait(lambda: any(e["run"]["status"] == "verified" for e in client.events()))
    phases = [e["run"]["phase"] for e in client.events() if e["run"]["id"] == run_id]
    assert phases[-1] == "done"
    shown = client.call("runs.show", repo=str(repo), run_id=run_id)
    assert shown["status"] == "verified"
    assert [r["id"] for r in client.call("runs.list", repo=str(repo))] == [run_id]
    assert shown["intent"]


def test_the_diff_shows_the_change_but_no_secrets(client: Client, repo: Path, fake: Fake) -> None:
    worktree = worktree_of(repo)
    fake.steps({"write": {cart(worktree): FIXED, str(Path(worktree) / ".env"): "TOKEN=x\n"}})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )

    diff = client.call("runs.diff", repo=str(repo), run_id=run_id)

    assert "+# fixed" in diff["text"]
    assert ".env" not in diff["text"]
    assert diff["truncated"] is False


def test_only_one_agent_run_works_at_a_time(client: Client, repo: Path, fake: Fake) -> None:
    fake.steps({"sleep": 30})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    first = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(fake.log.exists)

    second = client.reply(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )

    assert second["error"]["code"] == -32001
    assert f"run #{first} is still working" in second["error"]["message"]
    client.call("runs.cancel", repo=str(repo), run_id=first)


def test_a_cancelled_run_resumes_from_its_checkpoint(
    client: Client, repo: Path, fake: Fake
) -> None:
    fixed = {"write": {cart(worktree_of(repo)): FIXED}}
    fake.steps({"sleep": 30, **fixed}, fixed)
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(fake.log.exists)  # the agent is mid-turn

    client.call("runs.cancel", repo=str(repo), run_id=run_id)

    client.wait(lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["interrupted"])
    shown = client.call("runs.show", repo=str(repo), run_id=run_id)
    assert shown["status"] == "running"
    assert shown["phase"] == "execute"

    resumed = client.call("runs.resume", repo=str(repo), run_id=run_id, review=False)

    assert not resumed["interrupted"]
    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )
    assert client.call("runs.show", repo=str(repo), run_id=run_id)["status"] == "verified"
    refused = client.reply("runs.resume", repo=str(repo), run_id=run_id)
    assert refused["error"]["code"] == -32001


def test_a_run_stopped_by_the_provider_limit_says_so(
    client: Client, repo: Path, fake: Fake
) -> None:
    fake.steps({"fail": "ERROR: You've hit your usage limit. Try again later."})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]

    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )
    shown = client.call("runs.show", repo=str(repo), run_id=run_id)
    assert shown["status"] == "failed"
    assert shown["failure"]["kind"] == "limit"
    # A limit stops the run. JAMNIK does not call the agent again on its own.
    assert len(fake.log.read_text().splitlines()) == 1


def test_the_typescript_contract_matches_the_core_models() -> None:
    assert PROTOCOL_TS.read_text() == runtime.typescript(), (
        "desktop/src/core/protocol.ts is stale: run `jamnik serve --typescript > "
        "desktop/src/core/protocol.ts`"
    )
