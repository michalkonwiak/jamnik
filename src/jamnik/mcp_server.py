"""MCP server: the same compile and verify contract for any MCP client (Cursor, Codex, Claude).

    jamnik mcp        # stdio

`compile` defaults to the offline backend. The client is already a model, so a second model
call is opt-in: pass `backend="claude"` or `backend="codex"` to spend one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from jamnik import memory, store
from jamnik.backends import make_backend
from jamnik.compiler import compile_task
from jamnik.render import Target, render
from jamnik.repo import scan
from jamnik.verify import TIMEOUT_S, verify

server = MCPServer(
    name="jamnik",
    instructions=(
        "Call `compile` with the user's request before starting a coding task and follow the "
        "returned prompt. If `questions` is not empty, ask the user, then call `compile` again "
        "with `answers`. When the work is done, call `verify` and report its verdicts; an "
        "`inconclusive` verdict says what still needs evidence. When the user explains a lasting "
        "project rule, call `remember`; the user confirms it before compiles use it."
    ),
)


@server.tool()
def compile(
    request: str,
    repo: str = ".",
    backend: str = "offline",
    model: str | None = None,
    answers: dict[str, str] | None = None,
    target: str = "markdown",
) -> dict[str, Any]:
    """Compile a rough request into a grounded task spec for this repository.

    Returns the rendered prompt, open questions (blocking), the compile id for `verify`,
    and the full TaskSpec. `backend` is offline (default, no model call), claude, or codex.
    `answers` maps each question's text to the user's answer. Each answer is kept as a
    candidate memory; `jamnik memory` confirms or rejects it.
    """
    root = scan(Path(repo))
    for question, answer in (answers or {}).items():
        memory.propose(root, question, answer)
    engine = make_backend(backend, model)
    compiled = compile_task(request, root, engine, answers or {})
    spec = compiled.spec
    compile_id = store.record(
        root.root, backend, engine.model if engine else None, spec, compiled.usage
    )
    return {
        "compile_id": compile_id,
        "ready": spec.ready,
        "questions": [q.model_dump() for q in spec.questions],
        "prompt": render(spec, Target(target)),
        "spec": spec.model_dump(mode="json"),
    }


@server.tool()
def remember(claim: str, repo: str = ".", source: str | None = None) -> dict[str, Any]:
    """Suggest a fact about this project for later compiles, such as a business rule the user
    explained. It is stored as a candidate; it reaches compiles only after the user runs
    `jamnik memory confirm <id>`. Give `source` when the fact describes one file: a change to
    that file marks the fact stale. Never pass credentials; they are refused."""
    try:
        m = memory.suggest(scan(Path(repo)), claim, source)
    except memory.MemoryRefused as e:
        return {"error": str(e)}
    return {"id": m.id, "status": m.status.value, "confirm_with": f"jamnik memory confirm {m.id}"}


@server.tool(name="verify")
def verify_tool(
    repo: str = ".", compile_id: int | None = None, timeout: int = TIMEOUT_S
) -> dict[str, Any]:
    """Check the working tree against a compiled spec (default: the latest) and store the
    evidence. Runs only commands the repository defines. Verdicts come from exit codes and
    git: confirmed, refuted, or inconclusive with the reason."""
    root = scan(Path(repo))
    entry = store.target(root.root, compile_id)
    if entry is None:
        raise ValueError("no compiled spec for this repository; call compile first")
    bundle = verify(entry.spec, entry.id, root, timeout)
    store.save_evidence(root.root, entry.id, bundle.refuted, bundle.model_dump_json())
    return {"refuted": bundle.refuted, **bundle.model_dump(mode="json")}


def main() -> None:
    server.run("stdio")
