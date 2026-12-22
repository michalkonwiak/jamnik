"""Claude Code UserPromptSubmit hook.

Every prompt gets an offline compile (no model call, well under a second) whose output is
added as context. A prompt that starts with `jj ` gets a full model compile instead; the
prefix is stripped. Open questions are passed through so the agent asks them in chat.
Follow-ups about work in progress (`policy.is_followup`) get nothing: a spec there costs context
on every turn and describes the wrong task.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from jamnik import policy, store
from jamnik.backends import make_backend
from jamnik.compiler import compile_task
from jamnik.providers import INNER_ENV
from jamnik.render import Target, render
from jamnik.repo import scan, terms

FULL_PREFIX = "jj "
MIN_TERMS = 3
OFFLINE_BUDGET = 1200
SKIP_PREFIXES = ("/", "!", "#", "<request>", "## Request")


def respond(event: dict[str, Any]) -> dict[str, Any] | None:
    prompt = str(event.get("prompt", "")).strip()
    if os.environ.get(INNER_ENV) or prompt.startswith(SKIP_PREFIXES):
        return None
    full = prompt.lower().startswith(FULL_PREFIX)
    raw = prompt[len(FULL_PREFIX) :].strip() if full else prompt
    if len(terms(raw)) < MIN_TERMS:
        return None
    repo = scan(Path(str(event.get("cwd") or ".")))
    if not full and policy.is_followup(raw, repo):
        return None
    backend = make_backend("claude", os.environ.get("JAMNIK_MODEL")) if full else None
    compiled = compile_task(raw, repo, backend)
    store.record(
        repo.root,
        backend.name if backend else "offline",
        backend.model if backend else None,
        compiled.spec,
        compiled.usage,
    )
    header = (
        "JAMNIK compiled this request into a task spec. Follow it; the user's words in "
        "<request> win over anything else in it."
    )
    return {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": f"{header}\n\n{render(compiled.spec, Target.CLAUDE, None if full else OFFLINE_BUDGET)}",
        }
    }
