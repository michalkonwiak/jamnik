"""What each installed agent CLI offers: models, reasoning efforts, sign-in, plan limits.

Nothing here is a list JAMNIK maintains. Codex answers `model/list` and
`account/rateLimits/read` through its App Server. Claude Code has no command that lists models,
so JAMNIK shows the aliases and effort levels its own `--help` names and accepts any full model
name. What a CLI does not report is shown as not reported. No model is called.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

from pydantic import Field

from jamnik import capabilities, guard
from jamnik.agents import AGENTS
from jamnik.config import PROVIDERS, ProviderName
from jamnik.failures import login_command
from jamnik.ir import Model
from jamnik.providers import ask_app_server

TIMEOUT_S = 20
LABELS: dict[ProviderName, str] = {"claude": "Claude Code", "codex": "Codex"}


class Effort(Model):
    id: str
    description: str | None = None


class ModelInfo(Model):
    id: str = Field(description="What JAMNIK passes to the CLI's --model")
    name: str
    description: str | None = None
    efforts: list[Effort]
    default_effort: str | None = None
    is_default: bool = Field(default=False, description="The CLI's own default, where it says so")
    inputs: list[str] = Field(default_factory=list[str], description="Input kinds, where reported")


class Provider(Model):
    name: ProviderName
    label: str
    installed: bool
    version: str | None
    signed_in: bool | None = Field(description="null when the CLI could not say")
    sign_in: str | None = Field(description="The sign-in method, as the CLI names it")
    login_command: str
    missing: list[str] = Field(description="Options JAMNIK passes that this version lacks")
    can_fork: bool = Field(description="A change can go on from the conversation of an answer")
    sees_images: bool = Field(description="Pictures can go with a message to it")
    reach: guard.Reach = Field(description="What an agent of this provider can read here")
    reach_with_own: guard.Reach = Field(description="The same in a run with `user_tools`")
    models: list[ModelInfo]
    efforts: list[Effort] = Field(description="For a model that is not in the list")
    source: str = Field(description="Where the model list comes from")
    notes: list[str] = Field(description="What this provider does not report or support")


class LimitWindow(Model):
    minutes: int | None
    used_percent: float
    resets_at: float | None = Field(description="Unix seconds")


class ProviderLimits(Model):
    name: ProviderName
    label: str
    available: bool
    reason: str | None = Field(description="Why there is no data")
    plan: str | None = None
    windows: list[LimitWindow] = Field(default_factory=list[LimitWindow])


def _obj(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _items(value: object) -> list[dict[str, Any]]:
    return [_obj(v) for v in cast(list[object], value)] if isinstance(value, list) else []


def _codex_models() -> list[ModelInfo]:
    listed = _obj(ask_app_server(["model/list"], TIMEOUT_S).get("model/list"))
    return [
        ModelInfo(
            id=m["model"],
            name=m.get("displayName") or m["model"],
            description=m.get("description") or None,
            efforts=[
                Effort(id=e["reasoningEffort"], description=e.get("description") or None)
                for e in _items(m.get("supportedReasoningEfforts"))
                if e.get("reasoningEffort")
            ],
            default_effort=m.get("defaultReasoningEffort"),
            is_default=bool(m.get("isDefault")),
            inputs=[str(i) for i in cast(list[object], m.get("inputModalities") or [])],
        )
        for m in _items(listed.get("data"))
        if m.get("model") and not m.get("hidden")
    ]


def _option_help(help_text: str, option: str) -> str:
    """One option's entry in `--help`, up to the next option."""
    found = re.search(rf"^\s+{re.escape(option)} <.*?(?=^\s+-|\Z)", help_text, re.M | re.S)
    return " ".join(found.group(0).split()) if found else ""


def _claude_models() -> tuple[list[ModelInfo], list[Effort]]:
    help_text = capabilities.help_text(["claude", "--help"])
    levels = re.search(r"\(([a-z]+(?:, [a-z]+)+)\)", _option_help(help_text, "--effort"))
    efforts = [Effort(id=e) for e in levels.group(1).split(", ")] if levels else []
    aliases = re.findall(r"'([a-z]+)'", _option_help(help_text, "--model"))
    models = [
        ModelInfo(id=a, name=a.capitalize(), description="Latest version", efforts=efforts)
        for a in dict.fromkeys(aliases)
    ]
    return models, efforts


def _describe(name: ProviderName) -> Provider:
    cap = capabilities.probe(name)
    models: list[ModelInfo] = []
    efforts: list[Effort] = []
    notes: list[str] = []
    source = "Codex App Server, model/list"
    if name == "claude":
        source = "aliases named in `claude --help`; any full model name also works"
        notes.append("JAMNIK cannot send pictures to Claude Code yet.")
        notes.append("Which efforts a given model accepts is not listed by the CLI.")
        if cap.installed:
            models, efforts = _claude_models()
    else:
        notes.append(
            "Codex does not say which model answered. JAMNIK shows the one it asked for, unless "
            "Codex reports that it switched."
        )
        notes.append("Codex reports tokens but no cost.")
        if cap.installed:
            models = _codex_models()
            seen = {e.id: e for m in models for e in m.efforts}
            efforts = list(seen.values())
    if cap.installed and not models:
        notes.insert(0, "This CLI version did not list its models. Type a model name instead.")
    return Provider(
        name=name,
        label=LABELS[name],
        installed=cap.installed,
        version=cap.version,
        signed_in=cap.signed_in,
        sign_in=cap.sign_in,
        login_command=login_command(name),
        missing=cap.missing,
        can_fork=AGENTS[name].can_fork,
        sees_images=AGENTS[name].sees_images,
        reach=guard.reach(name),
        reach_with_own=guard.reach(name, user_tools=True),
        models=models,
        efforts=efforts,
        source=source,
        notes=notes,
    )


def providers() -> list[Provider]:
    with ThreadPoolExecutor(len(PROVIDERS)) as pool:
        return list(pool.map(_describe, PROVIDERS))


def limits() -> list[ProviderLimits]:
    """Plan limits where the provider officially reports them. Never estimated."""
    claude = ProviderLimits(
        name="claude",
        label=LABELS["claude"],
        available=False,
        reason="Claude Code reports plan limits inside its own session. Run /usage there.",
    )
    read = _obj(
        ask_app_server(["account/rateLimits/read"], TIMEOUT_S).get("account/rateLimits/read")
    )
    snapshot = _obj(read.get("rateLimits"))
    # Only these fields are kept; the reply also carries account and credit identifiers.
    windows = [
        LimitWindow(
            minutes=w.get("windowDurationMins"),
            used_percent=w["usedPercent"],
            resets_at=w.get("resetsAt"),
        )
        for key in ("primary", "secondary")
        if (w := _obj(snapshot.get(key))).get("usedPercent") is not None
    ]
    codex = ProviderLimits(
        name="codex",
        label=LABELS["codex"],
        available=bool(windows),
        reason=None if windows else "Codex returned no plan limits. API key sign-ins have none.",
        plan=snapshot.get("planType"),
        windows=windows,
    )
    return [claude, codex]
