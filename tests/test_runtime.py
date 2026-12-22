"""The Core protocol (`jamnik serve`) as the desktop app sees it: JSON lines in, JSON lines out."""

import signal
from pathlib import Path

import pytest

from jamnik import loop, runtime
from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client
from tests.test_loop import interrupted_run

PROTOCOL_TS = Path(__file__).parents[1] / "desktop" / "src" / "core" / "protocol.ts"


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


def test_cancel_works_when_core_was_started_with_sigint_ignored(
    client: Client, repo: Path, fake: Fake
) -> None:
    # A shell's background job ignores SIGINT, and the run's process inherits that.
    fake.steps({"sleep": 30})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        run_id = client.call(
            "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
        )["run_id"]
    finally:
        signal.signal(signal.SIGINT, before)
    client.wait(fake.log.exists)

    client.call("runs.cancel", repo=str(repo), run_id=run_id)

    client.wait(lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["interrupted"])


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


def test_the_desktop_shell_forwards_exactly_the_core_methods() -> None:
    """The Rust shell's allow-list mirrors `runtime.METHODS`; a method missing there is
    unreachable from the app, and an extra one would be forwarded to nothing."""
    import re

    shell = (PROTOCOL_TS.parents[2] / "src-tauri" / "src" / "lib.rs").read_text()
    block = shell[shell.index("const METHODS") : shell.index("];", shell.index("const METHODS"))]
    assert set(re.findall(r'"([a-z._]+)"', block)) == set(runtime.METHODS)


def _finished_run(client: Client, repo: Path, request: str) -> int:
    compiled = client.call("compile", repo=str(repo), request=request)
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    client.wait(
        lambda: client.call("runs.show", repo=str(repo), run_id=run_id)["status"] != "running"
    )
    return run_id


def test_history_search_matches_every_word_of_the_request(
    client: Client, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    run_id = _finished_run(client, repo, "Popraw zaokrąglanie RABATU w koszyku")
    client.call("projects.add", repo=str(repo))

    def search(query: str) -> list[int]:
        return [r["id"] for r in client.call("runs.search", query=query)]

    assert search("rabatu ZAOKRĄGLANIE") == [run_id]
    assert search(f"#{run_id} verified") == [run_id]
    assert search("rabatu nieobecne") == []
    client.call("projects.remove", repo=str(repo))
    assert search("rabatu") == [], "a project the user removed stays out of a global search"
    assert client.call("runs.search", query="rabatu", repo=str(repo))[0]["id"] == run_id


def test_open_runs_are_the_undecided_ones_and_report_when_they_end(
    client: Client, repo: Path, fake: Fake
) -> None:
    client.call("projects.add", repo=str(repo))
    fake.steps({"sleep": 2, "write": {cart(worktree_of(repo)): FIXED}})
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")
    run_id = client.call(
        "runs.start", repo=str(repo), compile_id=compiled["compile_id"], agent="codex"
    )["run_id"]
    other = Client()
    try:
        # Until the run's process holds its lock, another Core sees nobody driving it.
        client.wait(lambda: not other.call("runs.open")[0]["interrupted"])
        other.wait(lambda: any(e["run"]["status"] == "verified" for e in other.events()))
        assert [r["id"] for r in other.call("runs.open")] == [run_id]
    finally:
        other.server.close()

    client.call("runs.drop", repo=str(repo), run_id=run_id)
    assert client.call("runs.open") == []


def test_a_run_that_ends_while_it_is_looked_at_is_reported_as_ended(
    client: Client, repo: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its process is gone a moment after its last state was read: that is not an interruption."""
    state = interrupted_run(repo)
    with loop.claimed(state.id):
        client.call("runs.list", repo=str(repo))
        real = loop.holder

        def ends_now(run_id: int) -> int | None:
            done = {"status": loop.Status.VERIFIED, "phase": loop.Phase.DONE}
            loop.save(state.model_copy(update=done))
            monkeypatch.setattr(loop, "holder", real)
            return None

        monkeypatch.setattr(loop, "holder", ends_now)
        client.wait(lambda: any(e["run"]["status"] == "verified" for e in client.events()), 5)
    assert not any(e["run"]["interrupted"] for e in client.events())


def test_a_fact_is_added_goes_stale_is_confirmed_again_and_undone(
    client: Client, shop: Path
) -> None:
    repo = str(shop)
    fact = client.call(
        "memory.add", repo=repo, claim="Discounts are percentages.", source="src/shop/cart.py"
    )
    assert client.call("memory.list", repo=repo)[0]["stale"] is None

    source = shop / "src" / "shop" / "cart.py"
    source.write_text(source.read_text() + "\n# edited\n")
    assert "changed" in client.call("memory.list", repo=repo)[0]["stale"]
    client.call("memory.repin", repo=repo, memory_id=fact["id"])
    assert client.call("memory.list", repo=repo)[0]["stale"] is None

    client.call("memory.forget", repo=repo, memory_id=fact["id"])
    assert client.call("memory.list", repo=repo) == []
    last = client.call("memory.events", repo=repo)[0]
    assert last["action"] == "forgotten"
    client.call("memory.revert", repo=repo, event_id=last["id"])
    assert [m["id"] for m in client.call("memory.list", repo=repo)] == [fact["id"]]


def test_memory_refuses_a_credential_and_a_file_that_is_not_there(
    client: Client, shop: Path
) -> None:
    secret = client.reply("memory.add", repo=str(shop), claim="key ghp_abcdefghijkl123")
    assert secret["error"]["code"] == -32001
    missing = client.reply("memory.add", repo=str(shop), claim="x is y", source="nope.py")
    assert missing["error"]["code"] == -32001
