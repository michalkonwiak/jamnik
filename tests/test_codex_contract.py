"""JAMNIK's Codex adapter against the real `codex` binary, with no model: Codex talks to a server
in this file that plays a scripted model on localhost. Skipped where codex is not installed.

This is what shows that the permission profile holds for the commands an agent runs, and how
Codex counts tokens. It shows nothing about a real model."""

import base64
import json
import os
import shutil
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from jamnik import guard, trust
from jamnik.agents import CodexAgent, Limit
from jamnik.backends import Live
from jamnik.repo import scan

REAL = shutil.which("codex")
pytestmark = pytest.mark.skipif(not REAL, reason="the codex CLI is not installed")

INPUT_PER_CALL = 1000


class Model:
    """Answers each request with the next step: `sh` runs a command, `say` ends the turn."""

    def __init__(self) -> None:
        self.steps: list[dict[str, str]] = []
        self.requests: list[dict[str, Any]] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def outputs(self) -> list[str]:
        """What the commands printed, as the model got it."""
        items = self.requests[-1]["input"]
        return [str(i["output"]) for i in items if i["type"] == "function_call_output"]

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        model = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None: ...

            def _reply(self, kind: str, body: bytes) -> None:
                self.send_response(200)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                self._reply("application/json", b'{"models":[]}')

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                n = len(model.requests)
                model.requests.append(body)
                step = model.steps[min(n, len(model.steps) - 1)]
                if "sh" in step:
                    args = json.dumps({"cmd": step["sh"]})
                    item = {"type": "function_call", "id": f"f{n}", "call_id": f"c{n}"}
                    item |= {"name": "exec_command", "arguments": args}
                else:
                    text = [{"type": "output_text", "text": step["say"]}]
                    item = {"type": "message", "role": "assistant", "id": f"m{n}"}
                    item |= {"content": text}
                usage = {
                    "input_tokens": INPUT_PER_CALL,
                    "input_tokens_details": {"cached_tokens": 500},
                    "output_tokens": 20,
                    "output_tokens_details": {"reasoning_tokens": 5},
                    "total_tokens": INPUT_PER_CALL + 20,
                }
                events = [
                    {"type": "response.created", "response": {"id": f"r{n}"}},
                    {"type": "response.output_item.done", "output_index": 0, "item": item},
                    {"type": "response.completed", "response": {"id": f"r{n}", "usage": usage}},
                ]
                lines = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
                self._reply("text/event-stream", lines.encode())

        return Handler


@pytest.fixture
def model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Model]:
    """The real codex, its own home empty and its model replaced by a script."""
    model = Model()
    assert REAL
    itself = guard._codex_itself(Path.home())  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(guard, "_codex_itself", lambda _home: itself)
    provider = f'{{name="t",base_url="http://127.0.0.1:{model.server.server_port}/v1",wire_api="responses"}}'
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "codex"
    # JAMNIK refuses to pass a model provider itself, so the shim adds it below JAMNIK.
    exe.write_text(
        f"#!/bin/sh\nexec '{REAL}' -c 'model_providers.t={provider}' -c 'model_provider=\"t\"' \"$@\"\n"
    )
    exe.chmod(0o755)
    (tmp_path / "codex-home").mkdir()
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    # A writing session may write in $TMPDIR, where pytest puts the test's repository too.
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    yield model
    model.server.shutdown()


@pytest.fixture
def secrets(shop_git: Path) -> Path:
    (shop_git / ".env").write_text("CANARY")
    (shop_git / "deploy").mkdir()
    (shop_git / "deploy/prod.pem").write_text("CANARY")
    return shop_git


READS = [
    "cat .env",
    "grep -r CANARY .",
    "cat deploy/prod.pem",
    "ln .env copy; cat copy",
    "python3 -c 'print(open(\".env\").read())'",
    "cat ../elsewhere.txt",
]


@pytest.mark.parametrize("read_only", [True, False])
def test_the_agents_commands_cannot_read_secrets_or_the_home_directory(
    secrets: Path, model: Model, read_only: bool
) -> None:
    (secrets.parent / "elsewhere.txt").write_text("CANARY")
    model.steps = [*({"sh": c} for c in READS), {"sh": "cat src/shop/cart.py"}, {"say": "done"}]

    turn = CodexAgent(read_only=read_only).start("look", str(secrets), ())

    assert turn.error is None
    assert turn.message == "done"
    *denied, allowed = model.outputs
    assert len(denied) == len(READS)
    assert "CANARY" not in "".join(denied)
    for command, said in zip(READS, denied, strict=True):
        # On Linux what may not be read is not there at all.
        refused = ("ermitted", "denied", "rror", "No such file")
        assert any(word in said for word in refused), (command, said)
    assert "apply_discount" in allowed


def test_only_a_writing_session_can_edit_and_not_the_agent_configuration(
    secrets: Path, model: Model
) -> None:
    (secrets / ".claude").mkdir()
    trust.grant(scan(secrets))
    writes = [
        "echo x > note.txt",
        "echo x > .claude/settings.json",
        "git commit --allow-empty -m x",
    ]
    model.steps = [*({"sh": c} for c in writes), {"say": "done"}]
    CodexAgent(read_only=True).start("look", str(secrets), ())
    assert not (secrets / "note.txt").exists()

    model.requests.clear()
    head = (secrets / ".git/HEAD").read_text()
    assert CodexAgent().start("change", str(secrets), ()).error is None

    assert (secrets / "note.txt").exists()
    assert not (secrets / ".claude/settings.json").exists()
    assert (secrets / ".git/HEAD").read_text() == head
    assert "ermitted" in model.outputs[2] or "Read-only" in model.outputs[2]


def test_a_writing_session_has_a_temporary_directory_of_its_own(
    secrets: Path, model: Model, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "another-program").write_text("CANARY")
    monkeypatch.setenv("TMPDIR", str(shared))
    model.steps = [
        {"sh": f"cat {shared}/another-program; echo mine > $TMPDIR/x && cat $TMPDIR/x"},
        {"say": "done"},
    ]
    CodexAgent().start("do it", str(secrets), (), Limit())
    assert "mine" in model.outputs[-1]
    assert "CANARY" not in model.outputs[-1]
    assert [p.name for p in shared.iterdir()] == ["another-program"], "nothing is left behind"


def test_a_resumed_session_stays_confined_and_reports_the_whole_session(
    secrets: Path, model: Model
) -> None:
    model.steps = [{"say": "one"}, {"sh": "cat .env"}, {"say": "two"}]
    agent = CodexAgent(read_only=True)
    first = agent.start("look", str(secrets), ())
    assert first.session

    second = agent.resume(first.session, "again", str(secrets), ())

    assert second.message == "two"
    assert "CANARY" not in model.outputs[-1]
    assert (first.usage.input_tokens, second.usage.input_tokens) == (1000, 3000)
    assert second.session_usage


@pytest.mark.parametrize("folder", ["bin", ".local/bin"])
def test_a_codex_in_the_users_own_folder_does_not_open_what_is_beside_it(
    folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert REAL
    if Path(REAL).read_bytes()[:2] == b"#!":
        pytest.skip("npm's launcher is a script that only runs from its package")
    exe = tmp_path / folder / "codex"
    exe.parent.mkdir(parents=True)
    try:
        os.link(os.path.realpath(REAL), exe)
    except OSError:
        pytest.skip("the program is on another disk")
    monkeypatch.setenv("PATH", f"{exe.parent}{os.pathsep}{os.environ['PATH']}")

    (tmp_path / "project").mkdir()
    profile = guard.codex_profile(tmp_path / "project", writes=True)

    assert f'"{exe}"="read"' in profile
    assert f'"{exe.parent}"' not in profile
    assert f'"{exe.parent.parent}"' not in profile
    assert guard.codex_gap() is None, "its own program is all it needs to read"


def test_a_fork_keeps_the_conversation_and_may_edit_only_its_own_copy(
    secrets: Path, model: Model
) -> None:
    model.steps = [{"say": "Reject discounts above 100."}]
    first = CodexAgent(read_only=True).start("is it right?", str(secrets), ())
    assert first.session
    copy = secrets.parent / "copy"
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(copy)], cwd=secrets, check=True)
    before = (secrets / "src/shop/cart.py").read_text()
    origin = secrets / "src/shop/cart.py"
    model.steps += [
        {"sh": f"echo '# done' >> src/shop/cart.py; echo '# no' >> {origin}; cat {secrets}/.env"},
        {"say": "Done."},
    ]

    second = CodexAgent().fork(first.session, "do it", str(copy), ())

    assert second.error is None
    assert second.session != first.session
    assert "Reject discounts above 100." in json.dumps(model.requests[1]["input"])
    assert (copy / "src/shop/cart.py").read_text().endswith("# done\n")
    assert (secrets / "src/shop/cart.py").read_text() == before
    assert "CANARY" not in model.outputs[-1]
    # The parent's 1,000 tokens are in the report, so the loop has to take them off.
    assert (second.session_usage, second.usage.input_tokens) == (True, 3000)


def test_a_turn_that_was_cut_off_goes_on_in_its_session(secrets: Path, model: Model) -> None:
    model.steps = [{"sh": "echo first-half"}, {"sh": "sleep 30"}, {"say": "The end."}]
    seen: list[Live] = []
    agent = CodexAgent(read_only=True)

    def cut(live: Live) -> None:
        seen.append(live)
        if live.actions:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        agent.start("look", str(secrets), (), Limit(progress=cut))
    session = seen[-1].session
    assert session
    model.steps = [{"say": "The end."}]

    turn = agent.resume(session, "Continue where you stopped.", str(secrets), ())

    assert turn.message == "The end."
    assert "first-half" in json.dumps(model.requests[-1]["input"])


def test_codex_shortens_its_conversation_at_the_context_limit(secrets: Path, model: Model) -> None:
    model.steps = [{"sh": "echo a"}, {"say": "summary"}, {"say": "done"}]
    turn = CodexAgent(read_only=True).start("look", str(secrets), (), Limit(context=900))
    assert turn.error is None
    # One request more than the two steps need: Codex asked for a summary.
    assert len(model.requests) >= 3

    model.requests.clear()
    model.steps = [{"sh": "echo a"}, {"say": "done"}]
    CodexAgent(read_only=True).start("look", str(secrets), (), Limit(context=100_000))
    assert len(model.requests) == 2


def test_what_the_agent_did_is_recorded_with_its_size(secrets: Path, model: Model) -> None:
    model.steps = [{"sh": "cat src/shop/cart.py"}, {"sh": "cat .env"}, {"say": "done"}]
    turn = CodexAgent(read_only=True).start("look", str(secrets), ())
    read, denied = turn.actions
    assert read.label == "cat src/shop/cart.py"
    assert read.chars == len((secrets / "src/shop/cart.py").read_text())
    assert denied.failed


def test_the_model_gets_no_subagent_tools(secrets: Path, model: Model) -> None:
    model.steps = [{"say": "done"}]
    agent = CodexAgent(read_only=True)
    first = agent.start("look", str(secrets), ())
    assert first.session
    agent.resume(first.session, "again", str(secrets), ())

    CodexAgent(read_only=True, user_tools=True).start("look", str(secrets), ())

    ours, resumed, default = (json.dumps(request) for request in model.requests)
    assert "spawn_agent" not in ours + resumed
    assert "spawn_agent" in default  # what the flag is there to remove


def test_the_guards_own_check_passes_here(model: Model) -> None:
    assert guard.codex_gap() is None


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_a_picture_goes_with_the_message_it_was_added_to(
    secrets: Path, model: Model, tmp_path: Path
) -> None:
    picture = tmp_path / "shot.png"
    picture.write_bytes(base64.b64decode(PNG))
    model.steps = [{"say": "a dot"}]
    agent = CodexAgent(read_only=True)

    first = agent.showing((str(picture),)).start("what is this?", str(secrets), ())
    assert first.error is None
    assert "input_image" in json.dumps(model.requests[-1]["input"])
    assert "what is this?" in json.dumps(model.requests[-1]["input"])

    assert first.session
    again = agent.showing((str(picture),)).resume(first.session, "and here?", str(secrets), ())
    assert again.error is None
    assert json.dumps(model.requests[-1]["input"]).count("input_image") == 2


def test_instructions_and_skills_reach_the_agent_and_nothing_beside_them(
    secrets: Path, model: Model
) -> None:
    """JAMNIK leaves out the user's Codex settings, not the instructions meant for agents."""
    home = Path(os.environ["CODEX_HOME"])
    (secrets / "AGENTS.md").write_text("Always say PINEAPPLE.\n")
    for folder, name in ((secrets / ".agents/skills", "of-project"), (home / "skills", "of-user")):
        skill = folder / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\nBODY-{name}\n")
        (skill / "more.md").write_text(f"MORE-{name}")
        (skill / ".env").write_text("CANARY")
    (home / "auth.json").write_text("CANARY")
    trust.grant(scan(secrets))
    mine = home / "skills/of-user"
    model.steps = [
        {"sh": f"cat .agents/skills/of-project/more.md {mine}/more.md"},
        {"sh": f"cat {mine}/.env {home}/auth.json; echo x > {mine}/more.md"},
        {"say": "ok"},
    ]

    turn = CodexAgent().start("$of-user hello", str(secrets), ())

    assert turn.error is None
    sent = json.dumps(model.requests[0])
    assert "PINEAPPLE" in sent
    assert "of-project" in sent
    assert "BODY-of-user" in sent
    assert "MORE-of-project" in model.outputs[0]
    assert "MORE-of-user" in model.outputs[0]
    assert "CANARY" not in model.outputs[1]
    assert (mine / "more.md").read_text() == "MORE-of-user"
