"""Which provider, model, and reasoning effort each kind of model work uses.

Three roles call a model: `compile` (optional; offline unless the user picks a provider),
`implement` (the agent's turns), and `review` (the deep level's model review). For each role the
most specific choice wins: the task's own, the project's, the global one, then the default.

Choices live in JAMNIK's own store, never in the repository: a repository must not be able to
pick what the user's account is billed for. Only names are kept. How a CLI signs in is the CLI's
business (ADR 0012, ADR 0025).
"""

from __future__ import annotations

import shutil
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import Field

from jamnik import store
from jamnik.budget import Caps
from jamnik.ir import Model

ProviderName = Literal["claude", "codex"]
ROLES = ("compile", "implement", "review")
PROVIDERS: tuple[ProviderName, ...] = ("claude", "codex")


class Choice(Model):
    provider: Literal["offline", "claude", "codex"] = Field(
        description="offline (no model call) is only for compile"
    )
    # Passed to the CLI as an argument, so neither may start with a dash.
    model: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]*$",
        max_length=120,
        description="As the CLI's --model takes it; null leaves the choice to the CLI",
    )
    effort: str | None = Field(
        default=None, pattern=r"^[a-z]{1,20}$", description="null leaves it to the CLI"
    )


class ModelSettings(Model):
    """One scope's choices. A role left null inherits from the next scope."""

    compile: Choice | None = None
    implement: Choice | None = None
    review: Choice | None = None
    # The most any run may use unless the user says otherwise for that run.
    caps: Caps | None = None


class Scope(StrEnum):
    TASK = "task"
    PROJECT = "project"
    GLOBAL = "global"
    DEFAULT = "default"


class Resolved(Model):
    choice: Choice
    scope: Scope = Field(description="Where the choice comes from")


class SettingsView(Model):
    everywhere: ModelSettings
    project: ModelSettings | None
    compile: Resolved
    implement: Resolved
    review: Resolved
    caps: Caps


class BadSettings(ValueError):
    pass


GLOBAL_SCOPE = ""


def load(repo: Path | None) -> ModelSettings:
    raw = store.setting(str(repo) if repo else GLOBAL_SCOPE)
    return ModelSettings.model_validate_json(raw) if raw else ModelSettings()


def save(repo: Path | None, settings: ModelSettings) -> None:
    for role in ("implement", "review"):
        choice: Choice | None = getattr(settings, role)
        if choice and choice.provider == "offline":
            raise BadSettings(f"{role} needs an agent CLI: claude or codex")
    store.save_setting(str(repo) if repo else GLOBAL_SCOPE, settings.model_dump_json())


def _usable() -> ProviderName:
    """The agent to start with when nobody chose one: installed, and not known to be signed out."""
    if not shutil.which("codex"):
        return "claude"
    if not shutil.which("claude"):
        return "codex"
    from jamnik import capabilities  # which imports this module, through the agents

    out = capabilities.signed_out("claude") and not capabilities.signed_out("codex")
    return "codex" if out else "claude"


def resolve(
    role: Literal["compile", "implement", "review"], repo: Path, task: Choice | None = None
) -> Resolved:
    if task:
        return Resolved(choice=task, scope=Scope.TASK)
    for scope, settings in ((Scope.PROJECT, load(repo)), (Scope.GLOBAL, load(None))):
        choice: Choice | None = getattr(settings, role)
        if choice:
            return Resolved(choice=choice, scope=scope)
    if role == "review":  # by default the model that did the work reviews it, in a fresh context
        return Resolved(choice=resolve("implement", repo).choice, scope=Scope.DEFAULT)
    provider = "offline" if role == "compile" else _usable()
    return Resolved(choice=Choice(provider=provider), scope=Scope.DEFAULT)


def caps(repo: Path | None) -> Caps:
    """The user's own limits here: the project's where it sets one, else the global one."""
    everywhere = load(None).caps or Caps()
    project = (load(repo).caps if repo else None) or Caps()
    return everywhere.model_copy(update=project.model_dump(exclude_none=True))


def view(repo: Path | None) -> SettingsView:
    """Every scope's choices and what applies. Without a repository, what a new one would get."""
    root = repo or Path(GLOBAL_SCOPE)
    return SettingsView(
        everywhere=load(None),
        project=load(repo) if repo else None,
        compile=resolve("compile", root),
        implement=resolve("implement", root),
        review=resolve("review", root),
        caps=caps(repo),
    )
