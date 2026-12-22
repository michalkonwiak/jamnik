"""Provider discovery, model settings, and what reaches the CLI. Fake CLIs only."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from jamnik import catalog, cli, config, providers
from jamnik.config import Choice, ModelSettings, Scope
from tests.agent_fakes import FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client

CLAUDE_HELP = """Options:
  --effort <level>                      Effort level for the current session
                                        (low, medium, high)
  --model <model>                       Model for the current session. Use an
                                        alias (e.g. 'fable' or 'opus') or a
                                        model's full name.
  -n, --name <name>                     Set a name (e.g. 'other')
"""
MODELS = {
    "data": [
        {
            "model": "gpt-x",
            "displayName": "GPT X",
            "description": "Fast.",
            "hidden": False,
            "isDefault": True,
            "defaultReasoningEffort": "low",
            "supportedReasoningEfforts": [
                {"reasoningEffort": "low", "description": "Quick"},
                {"reasoningEffort": "high", "description": "Slow"},
            ],
            "inputModalities": ["text"],
        },
        {"model": "gpt-hidden", "hidden": True},
    ]
}
LIMITS = {
    "accountId": "acct-private",
    "rateLimits": {
        "planType": "plus",
        "primary": {"usedPercent": 6, "windowDurationMins": 300, "resetsAt": 1797969006},
        "secondary": None,
    },
}

CLI = """#!{python}
import json, sys
args = sys.argv[1:]
if args == ["app-server"]:
    results = json.loads({results!r})
    for line in sys.stdin:
        m = json.loads(line)
        print(json.dumps({{"method": "noise", "params": {{}}}}), flush=True)
        if m["method"] in results:
            print(json.dumps({{"id": m["id"], "result": results[m["method"]]}}), flush=True)
        elif "id" in m:
            print(json.dumps({{"id": m["id"], "error": {{"code": -32601}}}}), flush=True)
elif "--help" in args:
    print({help!r})
"""


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", str(path))
    return path


def install(bin_dir: Path, name: str, help_text: str = "", **results: Any) -> None:
    exe = bin_dir / name
    answers = {"initialize": {}, **{k.replace("_", "/"): v for k, v in results.items()}}
    exe.write_text(CLI.format(python=sys.executable, results=json.dumps(answers), help=help_text))
    exe.chmod(0o755)


def test_models_and_efforts_come_from_the_installed_clis(bin_dir: Path) -> None:
    install(bin_dir, "claude", CLAUDE_HELP)
    install(bin_dir, "codex", model_list=MODELS)

    claude, codex = catalog.providers()

    assert [m.id for m in claude.models] == ["fable", "opus"]
    assert [e.id for e in claude.efforts] == ["low", "medium", "high"]
    assert [m.id for m in codex.models] == ["gpt-x"]
    assert codex.models[0].is_default
    assert [e.id for e in codex.models[0].efforts] == ["low", "high"]


def test_a_codex_that_cannot_list_models_is_still_usable(bin_dir: Path) -> None:
    install(bin_dir, "codex")

    claude, codex = catalog.providers()

    assert not claude.installed
    assert codex.models == []
    assert "Type a model name" in codex.notes[0]


def test_plan_limits_are_shown_as_reported_and_never_with_the_account(bin_dir: Path) -> None:
    install(bin_dir, "codex")
    object_with_slash = {"initialize": {}, "account/rateLimits/read": LIMITS}
    (bin_dir / "codex").write_text(
        CLI.format(python=sys.executable, results=json.dumps(object_with_slash), help="")
    )

    claude, codex = catalog.limits()

    assert not claude.available
    assert claude.reason
    assert (codex.plan, codex.windows[0].used_percent, codex.windows[0].minutes) == ("plus", 6, 300)
    assert "acct-private" not in codex.model_dump_json()


def test_without_an_answer_the_limits_are_reported_as_unavailable(bin_dir: Path) -> None:
    install(bin_dir, "codex")
    _, codex = catalog.limits()
    assert not codex.available
    assert codex.windows == []


def test_the_app_server_is_asked_only_for_account_reads() -> None:
    with pytest.raises(providers.PolicyViolation):
        providers.ask_app_server(["thread/start"], 1)
    with pytest.raises(providers.PolicyViolation):
        providers.ask_app_server(["account/login/start"], 1)


def test_the_most_specific_choice_wins(tmp_path: Path) -> None:
    config.save(None, ModelSettings(implement=Choice(provider="claude", model="opus")))
    config.save(tmp_path, ModelSettings(implement=Choice(provider="codex", effort="high")))
    task = Choice(provider="codex", model="gpt-x")

    assert config.resolve("implement", tmp_path, task).scope is Scope.TASK
    assert config.resolve("implement", tmp_path).choice.effort == "high"
    assert config.resolve("implement", tmp_path / "other").choice.model == "opus"
    # A review with no choice of its own follows the implementing model.
    assert config.resolve("review", tmp_path).choice.effort == "high"
    assert config.resolve("compile", tmp_path).choice.provider == "offline"


@pytest.mark.parametrize("model", ["--dangerously-skip-permissions", "-c", "a b", ""])
def test_a_model_name_cannot_smuggle_an_option(model: str) -> None:
    with pytest.raises(ValueError, match="model"):
        Choice(provider="claude", model=model)


def test_an_agent_role_cannot_be_offline(client: Client) -> None:
    settings = {"implement": {"provider": "offline"}}
    assert client.reply("settings.set", settings=settings)["error"]["code"] == -32602


def test_a_run_uses_the_project_settings_and_says_what_it_asked_for(
    client: Client, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    choice = {"provider": "codex", "model": "gpt-x", "effort": "high"}
    view = client.call("settings.set", repo=str(repo), settings={"implement": choice})
    assert view["implement"]["scope"] == "project"
    compiled = client.call("compile", repo=str(repo), request="napraw rabat")

    run_id = client.call("runs.start", repo=str(repo), compile_id=compiled["compile_id"])["run_id"]
    show = lambda: client.call("runs.show", repo=str(repo), run_id=run_id)  # noqa: E731
    client.wait(lambda: show()["status"] != "running")

    argv = fake.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "gpt-x"
    assert 'model_reasoning_effort="high"' in argv
    run = show()
    assert (run["agent"], run["model"], run["effort"]) == ("codex", "gpt-x", "high")
    assert run["models"] == []  # Codex did not say which model answered


def test_the_cli_sets_and_unsets_a_choice(shop: Path) -> None:
    def config_cmd(*args: str) -> str:
        return CliRunner().invoke(cli.app, ["config", *args, "-C", str(shop)]).output

    assert "implement  codex gpt-x high   (project)" in config_cmd(
        "implement", "codex", "-m", "gpt-x", "--effort", "high", "--project"
    )
    assert "(project)" not in config_cmd("implement", "unset", "--project")


def test_without_a_choice_the_agent_that_is_signed_in_starts(
    client: Client, shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def default(name: str, claude: str, codex: str) -> str:
        folder = tmp_path / name
        folder.mkdir()
        for cli_name, says in (("claude", claude), ("codex", codex)):
            exe = folder / cli_name
            exe.write_text(f"#!/bin/sh\n{says}\n")
            exe.chmod(0o755)
        monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
        return client.call("settings.get", repo=str(shop_git))["implement"]["choice"]["provider"]

    out, inside = """echo '{"loggedIn":false}'; exit 1""", """echo '{"loggedIn":true}'"""
    codex_out, codex_in = "echo Not logged in; exit 1", "echo Logged in using ChatGPT"
    assert default("only-codex", out, codex_in) == "codex"
    assert default("both", inside, codex_in) == "claude"
    assert default("neither", out, codex_out) == "claude"
    assert default("cannot-say", "exit 3", codex_in) == "claude"
