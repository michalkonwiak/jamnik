from pathlib import Path

import pytest

from tests.protocol_client import Client


def skill(folder: Path, name: str, head: str) -> None:
    (folder / name).mkdir(parents=True)
    (folder / name / "SKILL.md").write_text(f"---\n{head}\n---\nBody\n")


def test_skills_of_the_project_and_the_user_are_listed_with_who_finds_them(
    client: Client, shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "me"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    skill(shop_git / ".agents/skills", "release", 'name: release\ndescription: "Writes notes"')
    skill(shop_git / ".claude/skills", "release", "name: release\ndescription: Writes notes")
    skill(home / ".codex/skills", "tidy", "description: >\n  Cleans up\n  a diff")
    (home / ".agents/skills/broken").mkdir(parents=True)

    found = client.call("skills.list", repo=str(shop_git))

    assert [(s["name"], s["scope"], s["agents"], s["description"]) for s in found] == [
        ("release", "project", ["claude", "codex"], "Writes notes"),
        ("tidy", "user", ["codex"], "Cleans up a diff"),
    ]


def test_only_the_names_of_mcp_servers_leave_core(
    client: Client, shop_git: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = tmp_path / "bin/codex"
    codex.parent.mkdir()
    codex.write_text(
        '#!/bin/sh\necho \'[{"name":"tracker","enabled":true,'
        '"transport":{"env":{"API_TOKEN":"CANARY"}}}]\'\n'
    )
    codex.chmod(0o755)
    monkeypatch.setenv("PATH", f"{codex.parent}:/usr/bin:/bin")

    client.call("extensions.list", repo=str(shop_git))
    reply = client.reply("extensions.list", repo=str(shop_git))

    assert reply["result"]["mcp"] == [{"name": "tracker", "enabled": True}]
    assert reply["result"]["instructions"] == {"AGENTS.md": ["codex"]}
    assert "CANARY" not in str(reply)
