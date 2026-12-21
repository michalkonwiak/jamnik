from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt

from jamnik import store
from jamnik.backends import Backend, BackendError, make_backend
from jamnik.compiler import Compiled, compile_task
from jamnik.ir import Severity, TaskSpec
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, scan
from jamnik.verify import TIMEOUT_S, Verdict, verify

app = typer.Typer(
    help="JAMNIK compiles rough requests into grounded, verifiable task specs for coding agents.",
    no_args_is_help=True,
    add_completion=False,
)
err = Console(stderr=True)

BackendOpt = Annotated[
    str, typer.Option("--backend", "-b", help="offline, claude, or codex", envvar="JAMNIK_BACKEND")
]
ModelOpt = Annotated[str | None, typer.Option("--model", "-m", envvar="JAMNIK_MODEL")]
RepoOpt = Annotated[Path, typer.Option("--repo", "-C", help="Repository root")]
MAX_ROUNDS = 2
SEVERITY_STYLE = {Severity.ERROR: "red", Severity.WARNING: "yellow", Severity.INFO: "dim"}


def _read_request(request: list[str] | None) -> str:
    text = " ".join(request or []).strip()
    if not text or text == "-":
        text = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    if not text:
        raise typer.BadParameter("give a request as an argument or on stdin")
    return text


def _ask(spec: TaskSpec) -> dict[str, str]:
    answers: dict[str, str] = {}
    for q in spec.questions:
        err.print(f"\n[bold]{q.id}[/bold] {q.text}")
        for i, opt in enumerate(q.options, 1):
            err.print(f"  {i}. {opt}")
        reply = Prompt.ask("answer (number or text)", console=err).strip()
        if reply.isdigit() and 1 <= int(reply) <= len(q.options):
            reply = q.options[int(reply) - 1]
        answers[q.text] = reply
    return answers


def _compile(raw: str, repo: Repo, backend: Backend | None, interactive: bool) -> Compiled:
    answers: dict[str, str] = {}
    with err.status(f"compiling with {backend.name if backend else 'offline'}..."):
        compiled = compile_task(raw, repo, backend, answers)
    for _ in range(MAX_ROUNDS):
        if not (compiled.spec.questions and interactive):
            break
        answers |= _ask(compiled.spec)
        with err.status("recompiling with your answers..."):
            compiled = compile_task(raw, repo, backend, answers)
    store.record(
        repo.root,
        backend.name if backend else "offline",
        backend.model if backend else None,
        compiled.spec,
        compiled.usage,
    )
    return compiled


def _report(compiled: Compiled, text: str) -> None:
    for d in compiled.spec.diagnostics:
        err.print(f"[{SEVERITY_STYLE[d.severity]}]{d.code} {d.severity}: {d.message}[/]")
    u = compiled.usage
    cost = f", ${u.cost_usd:.4f}" if u and u.cost_usd is not None else ""
    took = f", {u.seconds:.1f}s" if u else ""
    status = "ready" if compiled.spec.ready else "needs answers"
    err.print(
        f"[dim]{compiled.spec.kind}, risk {compiled.spec.risk}, {status}, "
        f"≈{estimate_tokens(text)} tokens{took}{cost}[/dim]"
    )


@app.command("compile")
def compile_cmd(
    request: Annotated[
        list[str] | None, typer.Argument(help="The request; '-' reads stdin")
    ] = None,
    backend: BackendOpt = "offline",
    model: ModelOpt = None,
    target: Annotated[Target, typer.Option("--target", "-t")] = Target.MARKDOWN,
    as_json: Annotated[bool, typer.Option("--json", help="Print the TaskSpec as JSON")] = False,
    copy: Annotated[
        bool, typer.Option("--copy", help="Also copy the prompt to the clipboard")
    ] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Compile a request into a task spec and print it."""
    raw = _read_request(request)
    try:
        compiled = _compile(raw, scan(repo_root), make_backend(backend, model), sys.stdin.isatty())
    except BackendError as e:
        err.print(f"[red]backend failed:[/red] {e}")
        raise typer.Exit(2) from e
    text = compiled.spec.model_dump_json(indent=2) if as_json else render(compiled.spec, target)
    typer.echo(text)
    if copy and shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=text, text=True, check=False)
    _report(compiled, text)


AGENTS = {"claude": Target.CLAUDE, "codex": Target.CODEX}


@app.command()
def run(
    request: Annotated[list[str] | None, typer.Argument()] = None,
    agent: Annotated[str, typer.Option("--agent", "-a", help="claude or codex")] = "claude",
    backend: BackendOpt = "offline",
    model: ModelOpt = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the confirmation")] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Compile a request, show the spec, then start an agent session with it."""
    if agent not in AGENTS:
        raise typer.BadParameter(f"agent must be one of {', '.join(AGENTS)}")
    raw = _read_request(request)
    repo = scan(repo_root)
    try:
        compiled = _compile(raw, repo, make_backend(backend, model), sys.stdin.isatty())
    except BackendError as e:
        err.print(f"[red]backend failed:[/red] {e}")
        raise typer.Exit(2) from e
    text = render(compiled.spec, AGENTS[agent])
    err.print(text)
    _report(compiled, text)
    if not compiled.spec.ready:
        err.print("[yellow]Open questions remain; the agent will be asked to raise them first.[/]")
    if not yes and not Confirm.ask(f"Start {agent} with this spec?", console=err, default=True):
        raise typer.Exit(1)
    os.chdir(repo.root)
    os.execvp(agent, [agent, text])


@app.command()
def log(limit: int = 10, repo_root: RepoOpt = Path(".")) -> None:
    """Show recent compiles for this repository."""
    for e in store.recent(scan(repo_root).root, limit):
        when = datetime.fromtimestamp(e.at).strftime("%Y-%m-%d %H:%M")
        cost = f" ${e.cost_usd:.4f}" if e.cost_usd is not None else ""
        err.print(f"[dim]{when} #{e.id} {e.backend}{cost}[/dim] {e.spec.kind}: {e.spec.raw[:90]}")


VERDICT_STYLE = {
    Verdict.CONFIRMED: "green",
    Verdict.REFUTED: "red",
    Verdict.INCONCLUSIVE: "yellow",
}


@app.command("verify")
def verify_cmd(
    repo_root: RepoOpt = Path("."),
    compile_id: Annotated[
        int | None, typer.Option("--id", help="Compile to verify (default: the latest)")
    ] = None,
    timeout: Annotated[int, typer.Option(help="Seconds per command")] = TIMEOUT_S,
    as_json: Annotated[bool, typer.Option("--json", help="Print the evidence bundle")] = False,
) -> None:
    """Check the working tree against a compiled spec and record the evidence.

    Exit code: 0 when nothing is refuted, 1 when a check is refuted, 2 when there is no spec.
    """
    repo = scan(repo_root)
    target = store.target(repo.root, compile_id)
    if target is None:
        err.print("[red]No compiled spec for this repository.[/red] Run `jamnik compile` first.")
        raise typer.Exit(2)
    bundle = verify(target.spec, target.id, repo, timeout)
    store.save_evidence(repo.root, target.id, bundle.refuted, bundle.model_dump_json())
    if as_json:
        print(bundle.model_dump_json(indent=2))
    else:
        err.print(f"[dim]spec #{target.id}: {target.spec.raw[:90]}[/dim]")
        for f in (*bundle.checks, *bundle.criteria):
            style = VERDICT_STYLE[f.verdict]
            err.print(
                f"[{style}]{f.verdict:12}[/{style}] {f.id:13} {f.statement}  [dim]{f.reason}[/dim]"
            )
        err.print(
            f"[dim]{len(bundle.changed_files)} changed files, diff {bundle.diff_sha256[:12]}, "
            f"HEAD {bundle.head[:12] or '-'}[/dim]"
        )
    raise typer.Exit(1 if bundle.refuted else 0)


@app.command()
def mcp() -> None:
    """Serve `compile` and `verify` over MCP (stdio) for Cursor, Codex, and Claude."""
    from jamnik.mcp_server import main

    main()


@app.command(hidden=True)
def hook() -> None:
    """Entry point for the Claude Code UserPromptSubmit hook. Never blocks the prompt."""
    from jamnik.hook import respond

    try:
        out = respond(json.loads(sys.stdin.read() or "{}"))
    except Exception as e:
        err.print(f"jamnik hook skipped: {e}")
        return
    if out:
        typer.echo(json.dumps(out))


HOOK_COMMAND = "hook"


@app.command()
def install(
    user: Annotated[bool, typer.Option("--user", help="Install for every project")] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Install the Claude Code prompt hook. Running it twice changes nothing."""
    exe = shutil.which("jamnik")
    if not exe:
        err.print(
            "[red]`jamnik` is not on PATH.[/red] Run `uv tool install .` in the JAMNIK repo first."
        )
        raise typer.Exit(1)
    base = Path.home() if user else scan(repo_root).root
    path = base / ".claude" / "settings.json"
    settings: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
    command = f"{exe} {HOOK_COMMAND}"
    groups: list[dict[str, Any]] = settings.setdefault("hooks", {}).setdefault(
        "UserPromptSubmit", []
    )
    groups[:] = [
        g
        for g in groups
        if not any(
            str(h.get("command", "")).endswith(f"jamnik {HOOK_COMMAND}") for h in g.get("hooks", [])
        )
    ]
    groups.append({"hooks": [{"type": "command", "command": command, "timeout": 180}]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n")
    err.print(f"Installed the prompt hook in {path}")
