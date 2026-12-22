from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt

from jamnik import (
    budget,
    catalog,
    config,
    core_version,
    doctor,
    guard,
    insights,
    loop,
    memory,
    outcomes,
    report,
    sandbox,
    store,
    tree,
    trust,
    usage,
)
from jamnik.agents import make_agent
from jamnik.backends import Backend, BackendError, make_backend
from jamnik.behavior import Behavior
from jamnik.compiler import Compiled, compile_task
from jamnik.intent import READ_ONLY, route
from jamnik.ir import Help, Mode, Severity, TaskSpec
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import Repo, scan
from jamnik.trace import trace_path
from jamnik.verify import TIMEOUT_S, Basis, Evidence, Verdict, VerifyLevel, verify

app = typer.Typer(
    help=(
        "JAMNIK runs a coding agent on your request and shows what it changed in your "
        "software and what the evidence supports.\n\n"
        'Start: `jamnik doctor`, `jamnik trust`, then `jamnik run --headless "your request"`, or '
        '`jamnik ask "your question"`.'
    ),
    no_args_is_help=True,
    add_completion=False,
)
err = Console(stderr=True)


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"jamnik {core_version()}")
        raise typer.Exit


@app.callback()
def _main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_show_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    pass


BackendOpt = Annotated[
    str | None,
    typer.Option(
        "--backend",
        "-b",
        help="offline, claude, or codex. Default: `jamnik config`, otherwise offline",
        envvar="JAMNIK_BACKEND",
    ),
]
ModelOpt = Annotated[str | None, typer.Option("--model", "-m", envvar="JAMNIK_MODEL")]
RepoOpt = Annotated[Path, typer.Option("--repo", "-C", help="Repository root")]
MaxContextOpt = Annotated[
    int | None,
    typer.Option(
        help="The largest conversation, in tokens. Claude Code is stopped at it; Codex shortens "
        "its own",
        min=20_000,
    ),
]
AtOpt = Annotated[
    str | None,
    typer.Option(
        "--at",
        help="Work from this branch or commit. Default: your files as they are, uncommitted work "
        "included",
    ),
]
CARRY_OUT = "Make the changes this answer recommends."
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


def _backend(name: str | None, model: str | None, repo: Repo) -> Backend | None:
    if name:
        return make_backend(name, model)
    choice = config.resolve("compile", repo.root).choice
    return make_backend(choice.provider, model or choice.model, choice.effort)


ModeOpt = Annotated[
    Mode | None,
    typer.Option(
        "--mode",
        help="ask, investigate, plan, and review change nothing and answer; implement and "
        "autopilot change files in a worktree; verify runs the checks. Default: read from the "
        "request",
    ),
]


def _compile(
    raw: str,
    repo: Repo,
    backend: Backend | None,
    interactive: bool,
    mode: Mode | None = None,
    basis: str = "",
    recorded_for: Path | None = None,
) -> tuple[Compiled, int]:
    answers: dict[str, str] = {}
    with err.status(f"compiling with {backend.name if backend else 'offline'}..."):
        compiled = compile_task(raw, repo, backend, answers, mode, basis)
    for _ in range(MAX_ROUNDS):
        if not (compiled.spec.questions and interactive):
            break
        asked = _ask(compiled.spec)
        answers |= asked
        for question, answer in asked.items():
            memory.propose(repo, question, answer)
        with err.status("recompiling with your answers..."):
            compiled = compile_task(raw, repo, backend, answers, mode, basis)
    backend = backend if compiled.usage else None  # only a change is compiled by a model
    compile_id = store.record(
        recorded_for or repo.root,
        backend.name if backend else "offline",
        backend.model if backend else None,
        compiled.spec,
        compiled.usage,
        backend.reasoning_effort if backend else None,
    )
    return compiled, compile_id


def _report(compiled: Compiled, text: str) -> None:
    for d in compiled.spec.diagnostics:
        err.print(f"[{SEVERITY_STYLE[d.severity]}]{d.code} {d.severity}: {d.message}[/]")
    u = compiled.usage
    cost = f", ${u.cost_usd:.4f}" if u and u.cost_usd is not None else ""
    took = f", {u.seconds:.1f}s" if u else ""
    status = "ready" if compiled.spec.ready else "needs answers"
    err.print(f"[dim]{compiled.spec.mode}: {compiled.spec.mode_reason}[/dim]", highlight=False)
    about = (
        "changes nothing"
        if compiled.spec.mode in READ_ONLY
        else f"{compiled.spec.kind}, risk {compiled.spec.risk}, {status}"
    )
    err.print(f"[dim]{about}, prompt ≈{estimate_tokens(text)} tokens{took}{cost}[/dim]")


@app.command("compile")
def compile_cmd(
    request: Annotated[
        list[str] | None, typer.Argument(help="The request; '-' reads stdin")
    ] = None,
    backend: BackendOpt = None,
    model: ModelOpt = None,
    target: Annotated[Target, typer.Option("--target", "-t")] = Target.MARKDOWN,
    as_json: Annotated[bool, typer.Option("--json", help="Print the TaskSpec as JSON")] = False,
    copy: Annotated[
        bool, typer.Option("--copy", help="Also copy the prompt to the clipboard")
    ] = False,
    mode: ModeOpt = None,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Compile a request into a task spec and print it."""
    raw = _read_request(request)
    try:
        repo = scan(repo_root)
        compiled, _ = _compile(raw, repo, _backend(backend, model, repo), sys.stdin.isatty(), mode)
    except BackendError as e:
        err.print(f"[red]backend failed:[/red] {e}")
        raise typer.Exit(2) from e
    text = compiled.spec.model_dump_json(indent=2) if as_json else render(compiled.spec, target)
    typer.echo(text)
    if copy and shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=text, text=True, check=False)
    _report(compiled, text)


@app.command()
def run(
    request: Annotated[list[str] | None, typer.Argument()] = None,
    agent: Annotated[
        str | None,
        typer.Option(
            "--agent", "-a", help="claude or codex. Default: `jamnik config`, else the first found"
        ),
    ] = None,
    backend: BackendOpt = None,
    model: ModelOpt = None,
    agent_model: Annotated[
        str | None, typer.Option("--agent-model", help="Model for the agent session")
    ] = None,
    effort: Annotated[
        str | None, typer.Option(help="Reasoning effort of the agent session (`jamnik models`)")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the confirmation")] = False,
    headless: Annotated[
        bool,
        typer.Option(
            help="Run without a terminal session: a change in a worktree, verified; an answer in "
            "place"
        ),
    ] = False,
    mode: ModeOpt = None,
    resume: Annotated[
        int | None, typer.Option("--resume", help="Continue a headless run by its id")
    ] = None,
    max_rounds: Annotated[
        int | None, typer.Option(help="Fix rounds after the first attempt. Default: by the mode")
    ] = None,
    max_tokens: Annotated[
        int | None,
        typer.Option(
            help="JAMNIK's budget for the run: stop past this many processed tokens. Default: by "
            "the mode"
        ),
    ] = None,
    max_usd: Annotated[
        float | None, typer.Option(help="Stop at this cost. Claude Code only: Codex reports none")
    ] = None,
    max_context: MaxContextOpt = None,
    at: AtOpt = None,
    from_run: Annotated[
        int | None, typer.Option(help="Carry out the answer of this run (headless only)")
    ] = None,
    carry: Annotated[
        bool,
        typer.Option(
            help="With --from-run, go on from that conversation where the agent can, instead of "
            "from the text of its answer"
        ),
    ] = True,
    review: Annotated[
        bool, typer.Option(help="Allow the model review at the deep level (one model call)")
    ] = True,
    level: Annotated[
        VerifyLevel | None,
        typer.Option(
            help="Verification level: fast (tests that depend on the change, never a full "
            "confirmation), standard, or deep (adds the model review). Default: deep for "
            "high-risk tasks, standard otherwise"
        ),
    ] = None,
    help_as: Annotated[
        Help,
        typer.Option(
            "--as",
            help="How much JAMNIK adds: direct (your words alone, no checks), enhance (where to "
            "look, the project's rules, checks afterwards), or spec. The first two run headless",
        ),
    ] = Help.SPEC,
    user_tools: Annotated[
        bool,
        typer.Option(
            "--user-tools",
            help="Give a headless agent your own MCP servers, skills, and Codex config",
        ),
    ] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Compile a request, then start an agent session with it.

    Interactive by default: the agent opens in this terminal. With --headless the agent runs
    in a new git worktree, `jamnik verify` checks its work, refuted checks go back to the same
    session, and the result is committed to the run's branch. Exit code 0 means verified.
    A request that asks for no change runs in your checkout and prints the agent's answer;
    exit code 0 then means it answered.
    """
    repo = scan(repo_root)
    saved = config.resolve("implement", repo.root).choice
    if agent is None or agent == saved.provider:
        agent_model, effort = agent_model or saved.model, effort or saved.effort
    agent = agent or saved.provider
    if agent not in loop.TARGETS:
        raise typer.BadParameter(f"agent must be one of {', '.join(loop.TARGETS)}")
    if headless or resume is not None:
        _require_trust(repo)
    if resume is not None:
        _resume_headless(repo, resume, review)
        return
    if from_run is not None:
        headless = True
    if help_as is not Help.SPEC:
        headless, backend = True, "offline"
    if (at is not None or max_context is not None) and not headless:
        raise typer.BadParameter("--at and --max-context need --headless")
    raw = _read_request([CARRY_OUT] if from_run is not None and not request else request)
    basis = _run_or_exit(repo_root, from_run) if from_run is not None else None
    said = next((x.answer for x in reversed(basis.exchanges) if x.answer), "") if basis else ""
    if basis is not None and mode is None:
        mode = Mode.IMPLEMENT
    try:
        with tree.read(repo, at) as code:
            compiled, compile_id = _compile(
                raw,
                code,
                _backend(backend, model, repo),
                sys.stdin.isatty() and not headless,
                mode,
                said,
                repo.root,
            )
    except tree.NoSuchCommit as e:
        raise typer.BadParameter(str(e)) from e
    except BackendError as e:
        err.print(f"[red]backend failed:[/red] {e}")
        raise typer.Exit(2) from e
    text = render(compiled.spec, loop.TARGETS[agent], help=help_as)
    if compiled.spec.mode is Mode.VERIFY and not headless:  # no agent, so no terminal session
        _require_trust(repo)
        headless = True
    if headless:
        _report(compiled, text)
        chosen = compiled.spec.mode
        spend = budget.propose(
            chosen,
            agent,
            repo,
            compiled.spec,
            effort,
            config.caps(repo.root),
            budget.Caps(max_tokens=max_tokens, max_usd=max_usd, max_context=max_context),
        )
        if spend.problem:
            raise typer.BadParameter(spend.problem)
        limits = loop.limits_for(
            chosen,
            max_rounds,
            spend.tokens,
            spend.usd,
            level,
            spend.context,
            spend.basis,
            help_as,
        )
        if chosen is Mode.VERIFY:
            agent, agent_model, effort = "", None, None
        reviewer = config.resolve("review", repo.root)
        try:
            state = loop.start(
                compiled.spec,
                compile_id,
                repo,
                agent,
                agent_model,
                limits,
                user_tools,
                effort,
                None if reviewer.scope is config.Scope.DEFAULT else reviewer.choice,
                ref=at,
                basis=basis,
                carry=carry,
                help=help_as,
            )
        except (ValueError, subprocess.CalledProcessError) as e:
            err.print(f"[red]cannot start a run:[/red] {e}")
            raise typer.Exit(2) from e
        if state.isolated:
            err.print(f"[dim]run #{state.id} in {state.worktree} on {state.branch}[/dim]")
        _print_start(state)
        _drive(state, compiled.spec, review)
        return
    err.print(text)
    _report(compiled, text)
    if not compiled.spec.ready:
        err.print("[yellow]Open questions remain; the agent will be asked to raise them first.[/]")
    if not yes and not Confirm.ask(f"Start {agent} with this spec?", console=err, default=True):
        raise typer.Exit(1)
    os.chdir(repo.root)
    options = ["--model", agent_model] if agent_model else []
    if effort:
        options += (
            ["--effort", effort]
            if agent == "claude"
            else ["-c", f"model_reasoning_effort={json.dumps(effort)}"]
        )
    os.execvp(agent, [agent, *options, text])


@app.command()
def ask(
    question: Annotated[list[str] | None, typer.Argument()] = None,
    mode: Annotated[
        Mode | None, typer.Option("--mode", help="ask, investigate, plan, or review")
    ] = None,
    agent: Annotated[str | None, typer.Option("--agent", "-a", help="claude or codex")] = None,
    max_tokens: Annotated[
        int | None, typer.Option(help="JAMNIK's budget for the answer, in processed tokens")
    ] = None,
    max_context: MaxContextOpt = None,
    at: AtOpt = None,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Ask about this project. One agent turn in your checkout; nothing is changed, no worktree
    is made, and the answer goes to stdout. Continue it with `jamnik runs reply`."""
    raw = _read_request(question)
    if mode is None:
        mode = found if (found := route(raw).mode) in READ_ONLY else Mode.ASK
    if mode not in READ_ONLY:
        raise typer.BadParameter(f"{mode} is not a question; use `jamnik run --mode {mode}`")
    run(
        request=[raw],
        agent=agent,
        backend="offline",
        headless=True,
        mode=mode,
        max_tokens=max_tokens,
        max_context=max_context,
        at=at,
        repo_root=repo_root,
    )


def _code_text(t: tree.Tree) -> str:
    """Which code a run works on, in one line."""
    at = (t.commit or "")[:10]
    files = f"{len(t.changed)} uncommitted file{'' if len(t.changed) == 1 else 's'}"
    match t.kind:
        case tree.TreeKind.LIVE:
            if not t.commit:
                return "your files as they are (no git commit here)"
            return (
                f"your checkout as it is: {at} with {files if t.changed else 'nothing uncommitted'}"
            )
        case tree.TreeKind.SNAPSHOT:
            return f"a copy of {at} with your {files}"
        case tree.TreeKind.COMMIT:
            return f"a copy of {t.ref + ', ' if t.ref else ''}{at}"


def _print_start(state: loop.RunState) -> None:
    """What the run works on, may read, and may spend, before it does."""
    if state.tree:
        err.print(f"[dim]code:   {_code_text(state.tree)}[/dim]", highlight=False)
        if left := state.tree.left_out:
            names = ", ".join(left[:5]) + (" ..." if len(left) > 5 else "")
            err.print(f"[yellow]not in it: {names}[/yellow]", highlight=False)
        if ignored := state.tree.ignored:
            names = ", ".join(ignored[:5]) + (" ..." if len(ignored) > 5 else "")
            err.print(f"[dim]not in it, ignored by git: {names}[/dim]", highlight=False)
    if not state.agent:
        return
    if state.basis:
        how = "goes on from its conversation" if state.basis.session else "gets its answer's text"
        moved = f"; {len(state.basis.changed)} files changed since" if state.basis.changed else ""
        err.print(f"[dim]builds on run #{state.basis.run_id}: {how}{moved}[/dim]", highlight=False)
    if state.protection:
        color = "red" if state.protection is guard.Protection.NONE else "dim"
        err.print(f"[{color}]reads:  {guard.describe(state.protection)}[/{color}]")
    cap = state.limits
    more = f", ${cap.max_usd:g}" if cap.max_usd else ""
    more += f", conversation up to {cap.max_context:,} tokens" if cap.max_context else ""
    err.print(
        f"[dim]budget: {cap.max_tokens:,} tokens{more} ({'; '.join(cap.basis)})[/dim]",
        highlight=False,
    )
    for hold in budget.HOLDS.get(state.agent, ()):
        set_here = {"tokens": True, "usd": cap.max_usd, "context": cap.max_context}[hold.limit]
        if set_here and hold.stop is not budget.Stop.INSIDE:
            err.print(f"[dim]        {hold.says}[/dim]", highlight=False)


def _resume_headless(repo: Repo, run_id: int, review: bool) -> None:
    state = loop.load(repo.root, run_id)
    entry = store.entry(repo.root, state.compile_id) if state else None
    if state is None or entry is None:
        err.print(f"[red]No run #{run_id} for this repository.[/red]")
        raise typer.Exit(2)
    if state.closed:
        err.print(f"[red]run #{run_id} was {state.closed}; its worktree is gone.[/red]")
        raise typer.Exit(2)
    if state.status is not loop.Status.RUNNING:
        err.print(f"[dim]run #{run_id} already ended: {state.status}[/dim]")
    _drive(state, entry.spec, review)


def _drive(state: loop.RunState, spec: TaskSpec, review: bool) -> None:
    # A parent that ignores SIGINT (a shell's background job) passes that on, and `runs.cancel`
    # would then do nothing.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    who = state.reviewer
    reviewer = None
    if not state.isolated:
        review = False
    if review and who:
        reviewer = make_backend(who.provider, who.model, who.effort)
    elif review:
        reviewer = make_backend(state.agent, state.model, state.effort)
    # Verify mode calls no agent, so it has no name; the loop never starts this one.
    agent = make_agent(
        state.agent or "codex",
        state.model,
        state.user_tools,
        state.effort,
        read_only=not state.isolated,
    )
    doing = f"{state.agent} working in" if state.agent else "running the checks in"
    try:
        with err.status(f"run #{state.id}: {doing} {state.worktree}..."):
            state = loop.drive(state, spec, agent, reviewer)
    except loop.RunBusy as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from e
    except KeyboardInterrupt:
        err.print(f"[yellow]run #{state.id} interrupted; the last checkpoint is kept.[/yellow]")
        err.print(f"continue with: jamnik run --resume {state.id}")
        raise typer.Exit(130) from None
    _report_run(state)
    raise typer.Exit(
        0
        if state.status in (loop.Status.VERIFIED, loop.Status.ANSWERED, loop.Status.CHANGED)
        else 1
    )


RUN_STYLE = {
    loop.Status.ANSWERED: "green",
    loop.Status.CHANGED: "yellow",
    loop.Status.NO_CHANGE: "dim",
    loop.Status.VERIFIED: "green",
    loop.Status.REFUTED: "red",
    loop.Status.FAILED: "red",
    loop.Status.OVER_BUDGET: "yellow",
    loop.Status.INCONCLUSIVE: "yellow",
    loop.Status.RUNNING: "dim",
}


def _report_run(state: loop.RunState) -> None:
    if state.mode in READ_ONLY:
        if state.message:
            typer.echo(state.message)
        _report_spend(state)
        if state.session and state.closed is None:
            err.print(f'[dim]go on:     jamnik runs reply {state.id} "..."[/dim]')
            if state.status is loop.Status.ANSWERED:
                err.print(f"[dim]do it:     jamnik run --from-run {state.id}[/dim]")
        return
    if state.message and not (state.bundle and state.bundle.changed_files):
        typer.echo(state.message)  # without a change the reply is all there is
    if found := report.of_run(state):
        _print_report(found)
    if state.review and not state.review.findings:
        err.print("[dim]review: no problems found[/dim]")
    if state.message and state.bundle and state.bundle.changed_files:
        err.print(f"[dim]agent: {state.message[:2000]}[/dim]")
    if state.preexisting:
        err.print(f"[yellow]failed before the run too: {', '.join(state.preexisting)}[/yellow]")
    if state.bundle:
        _print_confinement(state.bundle.runs)
    _report_spend(state)
    if not state.isolated or state.closed:
        return
    if state.commit:
        err.print(f"[dim]review it: git diff {state.base[:12]} {state.branch}[/dim]")
    else:
        err.print(f"[dim]the uncommitted work is in {state.worktree}[/dim]")
    if state.phase is loop.Phase.DONE:
        err.print(f"[dim]take it:   jamnik runs take {state.id}[/dim]")
        err.print(f"[dim]drop it:   jamnik runs drop {state.id}[/dim]")
    elif state.status is loop.Status.OVER_BUDGET and state.session:
        err.print(f"[dim]go on:     jamnik runs reply {state.id}   (the same budget again)[/dim]")
        err.print(f"[dim]drop it:   jamnik runs drop {state.id}[/dim]")


def _report_spend(state: loop.RunState) -> None:
    if state.note:
        err.print(f"[yellow]{state.note[:600]}[/yellow]")
    style = RUN_STYLE[state.status]
    rounds = f" after {state.rounds} fix rounds" if state.rounds else ""
    said = f"[{style}]run #{state.id} {state.status.replace('_', ' ')}[/{style}]{rounds}"
    if not state.agent:
        err.print(f"{said}; no model was called")
        return
    asked = " ".join(p for p in (state.agent, state.model or "default model", state.effort) if p)
    used = f"; it reported {', '.join(state.models)}" if state.models else ""
    err.print(f"[dim]ran on {asked}{used}[/dim]")
    err.print(f"{said}, {state.agent_seconds:.0f}s in the agent")
    if spend := usage.of_run(state):
        _print_spend(spend)


def _print_spend(u: usage.RunUsage) -> None:
    calls = f" in {u.requests} model calls" if u.requests else ""
    cost = f", about ${u.cost_usd:.2f} at API prices by the CLI's estimate" if u.cost_usd else ""
    err.print(f"[dim]{u.processed:,} tokens processed{calls}{cost}[/dim]", highlight=False)
    again = f", {u.cached_input:,} read again from cache" if u.cached_input is not None else ""
    err.print(
        f"[dim]  {u.fresh_input:,} new input{again}, {u.output:,} output[/dim]", highlight=False
    )
    if u.peak_context:
        err.print(f"[dim]  largest context {u.peak_context:,} tokens[/dim]", highlight=False)
    for cause in u.causes:
        err.print(f"[dim]  {cause}[/dim]", highlight=False)
    if usage.warns(u):
        err.print(
            f"[yellow]{u.budget_spent:,} of the {u.budget:,} tokens JAMNIK allows this run. This is "
            "JAMNIK's own budget, not your plan's limit; --max-tokens changes it.[/yellow]",
            highlight=False,
        )


runs_app = typer.Typer(help="Headless runs: list them, take a run's change, or drop it.")
app.add_typer(runs_app, name="runs")


@runs_app.callback(invoke_without_command=True)
def runs(ctx: typer.Context, limit: int = 10, repo_root: RepoOpt = Path(".")) -> None:
    """Show recent headless runs for this repository."""
    if ctx.invoked_subcommand:
        return
    for raw in store.runs(scan(repo_root).root, limit):
        s = loop.RunState.model_validate_json(raw)
        style = RUN_STYLE[s.status]
        where = s.closed or s.branch or s.mode
        if s.status is loop.Status.RUNNING and loop.holder(s.id) is None:
            where = f"interrupted, continue with: jamnik run --resume {s.id}"
        err.print(
            f"#{s.id} [{style}]{s.status:12}[/{style}] {s.agent:6} {s.phase:8} "
            f"rounds {s.rounds} tokens {s.tokens} {where}"
        )


@runs_app.command("stats")
def runs_stats(limit: int = 200, repo_root: RepoOpt = Path(".")) -> None:
    """What the repository's checks caught in recent runs, what you kept, and what it cost."""
    states = [loop.RunState.model_validate_json(r) for r in store.runs(scan(repo_root).root, limit)]
    if not states:
        err.print('No headless runs in this repository yet: jamnik run --headless "..."')
        return
    o = outcomes.summarize(states)
    statuses = ", ".join(f"{n} {status}" for status, n in sorted(o.statuses.items()))
    err.print(f"{o.runs} runs: {statuses}")
    err.print(
        f"Checks caught the agent's work in {o.caught}: {o.fixed_before_review} fixed by the agent "
        f"before you saw them ({o.fix_turns} fix turns), {o.stopped} stopped as refuted."
    )
    err.print(f"You took {o.taken} and dropped {o.dropped}.")
    if o.verified_but_dropped:
        err.print(
            f"[yellow]{o.verified_but_dropped} verified runs were dropped: the checks passed work "
            "you did not want. Their criteria or the repository's checks may be missing a rule."
        )
    cost = f", ${o.cost_usd:.2f} reported" if o.cost_usd else ""
    err.print(f"Agents used {o.tokens:,} tokens{cost} in {o.agent_seconds / 60:.0f} min.")


def _run_or_exit(repo_root: Path, run_id: int) -> loop.RunState:
    state = loop.load(scan(repo_root).root, run_id)
    if state is None:
        err.print(f"[red]No run #{run_id} for this repository.[/red]")
        raise typer.Exit(2)
    return state


@runs_app.command("show")
def runs_show(run_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Print a run's report again: verdicts, the agent's reply, changed files, next steps."""
    state = _run_or_exit(repo_root, run_id)
    _report_run(state)
    if state.bundle and state.bundle.changed_files:
        err.print(f"[dim]changed: {', '.join(state.bundle.changed_files)}[/dim]")
    err.print(f"[dim]trace: {trace_path(state.id)}[/dim]", soft_wrap=True)


@runs_app.command("reply")
def runs_reply(
    run_id: int,
    text: Annotated[list[str] | None, typer.Argument()] = None,
    mode: Annotated[
        Mode | None, typer.Option("--mode", help="Go on in ask, investigate, plan, or review")
    ] = None,
    max_tokens: Annotated[
        int | None, typer.Option(help="What this turn may add. Default: the run's budget again")
    ] = None,
    max_context: MaxContextOpt = None,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Ask a follow-up in the same agent session, or let a run its budget stopped go on. Uses one
    more agent turn. To have an answer carried out: `jamnik run --from-run <id>`."""
    repo = scan(repo_root)
    _require_trust(repo)
    state = _run_or_exit(repo_root, run_id)
    asked = budget.Caps(max_tokens=max_tokens, max_context=max_context)
    limits = None
    if chosen := asked.model_dump(exclude_none=True):
        basis = {"basis": ["Chosen when the run went on"]} if max_tokens else {}
        limits = state.limits.model_copy(update=chosen | basis)
    try:
        state = loop.reply(state, " ".join(text or []).strip() or None, mode, limits)
    except loop.ReplyRefused as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e
    _resume_headless(repo, state.id, review=True)


@runs_app.command("take")
def runs_take(run_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Apply a finished run's change to your working tree, uncommitted, and remove the run's
    worktree and branch. Refuses, changing nothing, when the change does not apply."""
    state = _run_or_exit(repo_root, run_id)
    if state.closed:
        err.print(f"[red]run #{run_id} was already {state.closed}[/red]")
        raise typer.Exit(2)
    try:
        _, files = loop.take(state)
    except (loop.TakeRefused, loop.RunBusy) as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e
    if not files:
        err.print(f"run #{run_id} changed nothing; its worktree is removed")
        return
    err.print(f"[green]run #{run_id} taken[/green]: {', '.join(files)} changed in your tree")
    err.print("[dim]review with `git diff`, then commit[/dim]")


@runs_app.command("drop")
def runs_drop(run_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Remove a run's worktree and branch without touching your tree."""
    try:
        state = loop.drop(_run_or_exit(repo_root, run_id))
    except loop.RunBusy as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from e
    err.print(f"run #{run_id} {state.closed}")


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
    fast: Annotated[
        bool,
        typer.Option(
            "--fast",
            help="Run only the tests that depend on the change; never a full confirmation",
        ),
    ] = False,
) -> None:
    """Check the working tree against a compiled spec and record the evidence.

    Exit code: 0 when nothing is refuted, 1 when a check is refuted, 2 when there is no spec,
    3 when the repository is not trusted (`jamnik trust`).
    """
    repo = scan(repo_root)
    target = store.target(repo.root, compile_id)
    if target is None:
        err.print("[red]No compiled spec for this repository.[/red] Run `jamnik compile` first.")
        raise typer.Exit(2)
    _require_trust(repo)
    try:
        bundle = verify(
            target.spec,
            target.id,
            repo,
            timeout,
            VerifyLevel.FAST if fast else VerifyLevel.STANDARD,
        )
    except trust.Untrusted as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(3) from e
    store.save_evidence(repo.root, target.id, bundle.refuted, bundle.model_dump_json())
    if as_json:
        print(bundle.model_dump_json(indent=2))
    else:
        err.print(f"[dim]spec #{target.id}: {target.spec.raw[:90]}[/dim]")
        _print_report(report.build(bundle))
        err.print(
            f"[dim]{len(bundle.changed_files)} changed files, diff {bundle.diff_sha256[:12]}, "
            f"HEAD {bundle.head[:12] or '-'}[/dim]"
        )
        _print_confinement(bundle.runs)
    raise typer.Exit(1 if bundle.refuted else 0)


STATUS_STYLE = {
    report.Standing.PROBLEM: ("red", "problem"),
    report.Standing.DECIDE: ("yellow", "decide"),
    report.Standing.RISK: ("yellow", "possible"),
    report.Standing.UNVERIFIED: ("yellow", "unverified"),
    report.Standing.CONFIRMED: ("green", "confirmed"),
}
ADVICE_STYLE = {
    report.Advice.HOLD: "red",
    report.Advice.READ: "yellow",
    report.Advice.TAKE: "green",
}


def _print_report(r: report.Report) -> None:
    """The change report: advice first, then the behavior delta, then each item, most urgent
    first. Items that need nothing from the person take one line."""
    style = ADVICE_STYLE[r.advice]
    err.print(f"[bold {style}]{r.summary}[/bold {style}] [dim]({r.level} verification)[/dim]")
    _print_behavior(r.behavior)
    for item in r.items:
        color, label = STATUS_STYLE[item.status]
        model = " [dim](model)[/dim]" if item.basis is Basis.MODEL else ""
        err.print(f"[{color}]{label:10}[/{color}] {item.id:16} {item.title}{model}")
        if item.status is report.Standing.CONFIRMED:
            continue
        err.print(f"[dim]{'':27}{item.source}: {item.reason[:400]}[/dim]")
        for line in item.output.splitlines():
            err.print(f"{'':27}│ {line[:200]}", style="dim", markup=False, highlight=False)
        if item.action:
            err.print(f"{'':27}→ {item.action}")
    for skipped in r.not_run:
        err.print(f"[dim]not run: {skipped}[/dim]")


def _print_behavior(b: Behavior | None) -> None:
    """What changed in behavior, as tests show it, for the person to hold against the request."""
    if b is None:
        return
    sections = (
        ("added (the change's tests that fail before it)", b.added or ()),
        ("added (test files that do not load before it)", b.added_files),
        ("changed (old tests that fail on it)", b.changed),
        ("removed (old tests that fail on it)", b.removed),
    )
    shown = [(title, tests) for title, tests in sections if tests]
    if not shown and b.added is not None:
        err.print("[dim]behavior: no test shows a change in behavior[/dim]")
    for title, tests in shown:
        err.print(f"behavior {title}:")
        for test in tests[:20]:
            err.print(f"  {test}")
        if len(tests) > 20:
            err.print(f"  [dim]and {len(tests) - 20} more[/dim]")


def _print_confinement(runs: Sequence[Evidence]) -> None:
    """Say how the checks ran. Any unconfined check makes the whole line a warning."""
    if not runs:
        return
    if all(r.sandbox == sandbox.SEATBELT for r in runs):
        err.print(f"[dim]{sandbox.describe(sandbox.SEATBELT)}[/dim]")
    else:
        err.print(f"[yellow]{sandbox.describe(sandbox.NONE)}[/yellow]")


memory_app = typer.Typer(help="Facts JAMNIK learned from your answers: review, confirm, revert.")
app.add_typer(memory_app, name="memory")
MEMORY_STYLE = {
    memory.MemoryStatus.CANDIDATE: "yellow",
    memory.MemoryStatus.CONFIRMED: "green",
    memory.MemoryStatus.REJECTED: "dim",
    memory.MemoryStatus.FORGOTTEN: "dim",
}


def _memory_call(action: Callable[[], memory.Memory]) -> None:
    try:
        m = action()
    except memory.MemoryRefused as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from e
    err.print(f"#{m.id} [{MEMORY_STYLE[m.status]}]{m.status}[/] {m.claim}")


@memory_app.command("list")
def memory_list(
    all_: Annotated[bool, typer.Option("--all", help="Include rejected and forgotten")] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Show memories for this repository and your personal ones."""
    repo = scan(repo_root)
    for m in memory.listing(repo, include_inactive=all_):
        why = memory.staleness(repo, m)
        stale = f" [red](stale: {why}; not shown to agents)[/red]" if why else ""
        where = "user" if m.scope == memory.USER else "repo"
        source = f" [dim][{m.source}][/dim]" if m.source else ""
        err.print(
            f"#{m.id} [{MEMORY_STYLE[m.status]}]{m.status:9}[/] {where} {m.claim}{source}{stale}"
        )


@memory_app.command("add")
def memory_add(
    claim: Annotated[str, typer.Argument(help="The fact, in one sentence")],
    source: Annotated[
        str | None,
        typer.Option(help="Repository file the fact depends on; a change marks it stale"),
    ] = None,
    user: Annotated[
        bool, typer.Option("--user", help="A personal preference for every repo")
    ] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Add a confirmed fact."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.add(repo, claim, source, user))


@memory_app.command("confirm")
def memory_confirm(memory_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Let a candidate reach later compiles."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.confirm(repo, memory_id))


@memory_app.command("reject")
def memory_reject(memory_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Keep a memory out of compiles; a recurring answer will not promote it again."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.reject(repo, memory_id))


@memory_app.command("forget")
def memory_forget(memory_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Remove a memory from use. The audit log keeps it, and `revert` restores it."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.forget(repo, memory_id))


@memory_app.command("repin")
def memory_repin(memory_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Mark a stale fact as still true for its source file as it is now."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.repin(repo, memory_id))


@memory_app.command("log")
def memory_log(limit: int = 20, repo_root: RepoOpt = Path(".")) -> None:
    """Show the audit log, newest first."""
    for e in memory.events(scan(repo_root), limit):
        when = datetime.fromtimestamp(e.at).strftime("%Y-%m-%d %H:%M")
        was = f"{e.before.status} -> " if e.before else ""
        err.print(
            f"[dim]{when}[/dim] event #{e.id} memory #{e.memory_id} {e.action}: "
            f"{was}{e.after.status} {e.after.claim[:80]}"
        )


@memory_app.command("revert")
def memory_revert(event_id: int, repo_root: RepoOpt = Path(".")) -> None:
    """Undo one event from `jamnik memory log`."""
    repo = scan(repo_root)
    _memory_call(lambda: memory.revert(repo, event_id))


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


@app.command()
def serve(
    schema: Annotated[
        bool, typer.Option("--schema", help="Print the protocol's JSON Schema")
    ] = False,
    typescript: Annotated[
        bool, typer.Option("--typescript", help="Print the protocol as TypeScript types")
    ] = False,
) -> None:
    """Serve the Core protocol (JSON-RPC 2.0 over stdio) for the desktop app. No network port."""
    from jamnik import runtime

    if schema:
        typer.echo(json.dumps(runtime.schema(), indent=2))
        return
    if typescript:
        sys.stdout.write(runtime.typescript())
        return
    runtime.Server(sys.stdout).serve(sys.stdin)


def _require_trust(repo: Repo) -> None:
    try:
        trust.require(repo.root)
    except trust.Untrusted as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(3) from e


SURFACE_LABEL = {
    trust.SurfaceKind.CHECK: "check command",
    trust.SurfaceKind.CLAUDE_HOOK: "Claude Code hook",
    trust.SurfaceKind.CLAUDE_PERMISSIONS: "Claude Code permissions",
    trust.SurfaceKind.MCP_SERVER: "MCP server",
    trust.SurfaceKind.CLAUDE_FILES: "Claude Code project files",
    trust.SurfaceKind.CODEX_CONFIG: "Codex project config",
    trust.SurfaceKind.INSTRUCTIONS: "agent instructions",
}


@app.command("trust")
def trust_cmd(
    repo_root: RepoOpt = Path("."),
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Trust without asking")] = False,
    show: Annotated[bool, typer.Option("--show", help="Only show what trust would allow")] = False,
    revoke: Annotated[bool, typer.Option("--revoke", help="Stop trusting this repository")] = False,
) -> None:
    """Review what JAMNIK would run in this repository, then trust it.

    JAMNIK runs a repository's check commands and starts agents in it only when it is trusted.
    Trust covers the check commands and agent configuration as they are now; a new check
    command or a changed agent configuration needs trust again.
    """
    repo = scan(repo_root)
    if revoke:
        trust.revoke(repo)
        err.print(f"{repo.root} is no longer trusted.")
        return
    t = trust.status(repo)
    err.print(f"[bold]{t.root}[/bold]: {t.level}")
    runs = [s for s in t.surfaces if s.runs]
    idle = [s for s in t.surfaces if not s.runs]
    if runs:
        err.print("Runs or steers the agent during JAMNIK checks and runs:")
        for s in runs:
            err.print(
                f"  {SURFACE_LABEL[s.kind]:24} {s.detail}  [dim]{s.source}[/dim]", soft_wrap=True
            )
    if idle:
        err.print("Present, but JAMNIK runs do not load it:")
        for s in idle:
            err.print(
                f"  {SURFACE_LABEL[s.kind]:24} {s.detail}  [dim]{s.source}[/dim]", soft_wrap=True
            )
    for change in t.changes:
        err.print(f"[yellow]changed:[/yellow] {change}")
    try:
        confinement = sandbox.kind()
    except ValueError:
        confinement = sandbox.NONE
    style = "dim" if confinement == sandbox.SEATBELT else "yellow"
    err.print(f"[{style}]On this machine, {sandbox.describe(confinement)}.[/{style}]")
    if show or (t.level is trust.TrustLevel.TRUSTED):
        return
    if not t.owned:
        err.print("[red]This repository belongs to another user; JAMNIK will not trust it.[/red]")
        raise typer.Exit(3)
    if not yes:
        if not sys.stdin.isatty():
            err.print("Pass --yes to trust it without a prompt.")
            raise typer.Exit(3)
        if not Confirm.ask("Trust this repository?", console=err, default=False):
            raise typer.Exit(1)
    trust.grant(repo)
    err.print("Trusted.")


HOOK_COMMAND = "hook"
DOCTOR_STYLE = {
    doctor.Level.OK: "green",
    doctor.Level.WARN: "yellow",
    doctor.Level.FAIL: "red",
}


def _choice_text(choice: config.Choice | None) -> str:
    if choice is None:
        return "not set"
    if choice.provider == "offline":
        return "offline (no model call)"
    return " ".join(p for p in (choice.provider, choice.model or "default", choice.effort) if p)


@app.command("models")
def models_cmd() -> None:
    """List the installed agent CLIs, their models, and reasoning efforts. No model call."""
    for p in catalog.providers():
        if not p.installed:
            typer.echo(f"{p.label}: not installed")
            continue
        state = "sign-in unknown"
        if p.signed_in is not None:
            state = "signed in" if p.signed_in else f"signed out: run `{p.login_command}`"
        typer.echo(f"{p.label} {p.version or ''}: {state}")
        for m in p.models:
            efforts = ", ".join(f"{e.id}*" if e.id == m.default_effort else e.id for e in m.efforts)
            typer.echo(f"  {m.id}{' (default)' if m.is_default else ''}   {efforts}")
        typer.echo(f"  from: {p.source}")
        for note in p.notes:
            typer.echo(f"  {note}")


@app.command("usage")
def usage_cmd(
    days: Annotated[int, typer.Option(min=1, help="How far back to look")] = 30,
    everywhere: Annotated[
        bool, typer.Option("--all", help="Every repository, not only this one")
    ] = False,
    limits: Annotated[
        bool, typer.Option("--limits", help="Also ask the CLIs for your plan's limits")
    ] = False,
    export: Annotated[
        Path | None, typer.Option(help="Write the recorded calls to a .csv or .json file")
    ] = None,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Tokens, time, and cost of the model calls JAMNIK started, from local records."""
    if export and export.suffix not in {".csv", ".json"}:
        raise typer.BadParameter("export to a .csv or .json file")
    repo = None if everywhere else str(scan(repo_root).root)
    f = usage.UsageFilter(since=datetime.now().timestamp() - days * 86400, repo=repo)
    r = usage.report(f)
    typer.echo(f"last {days} days, {'every repository' if everywhere else 'this repository'}")
    typer.echo(f"total      {_usage_text(r.totals)}")
    for role in r.by_role:
        whose = "JAMNIK" if role.own else "agent"
        typer.echo(f"{role.role:<10} {_usage_text(role.totals)}   ({whose})")
    for m in r.by_model:
        name = f"{m.provider} {m.model or 'default model'}"
        source = "" if m.confirmed else "   (requested; the CLI did not report a model)"
        typer.echo(f"{name}: {_usage_text(m.totals)}{source}")
    d = r.delivery
    typer.echo(f"runs {d.runs}: verified {d.verified}, taken {d.taken}, dropped {d.dropped}")
    if d.tokens_per_taken is not None:
        typer.echo(f"per taken change: {d.tokens_per_taken:,} tokens, failed work included")
    seen = insights.find(f)
    if r.totals.calls:
        typer.echo("\nwhat stands out")
    for i in seen.found if r.totals.calls else []:
        where = f" (run {', '.join(f'#{x.id}' for x in i.runs)})" if i.runs else ""
        typer.echo(f"- {i.text}{where}")
        if i.try_this:
            typer.echo(f"  {i.try_this}")
    if seen.runs > seen.itemised:
        typer.echo(
            f"{seen.runs - seen.itemised} of {seen.runs} runs have no list of what the agent read."
        )
    if limits:
        for p in catalog.limits():
            for w in p.windows:
                resets = (
                    f", resets {datetime.fromtimestamp(w.resets_at):%b %d %H:%M}"
                    if w.resets_at
                    else ""
                )
                window = f"{w.minutes / 60:g} h window" if w.minutes else "limit"
                typer.echo(f"{p.label} {window}: {w.used_percent:.0f}% used{resets}")
            if not p.windows:
                typer.echo(f"{p.label} limits: {p.reason}")
    if export:
        export.write_text(usage.export(f, export.suffix))
        err.print(f"wrote {export}")


def _usage_text(t: usage.Totals) -> str:
    cost = ""
    if t.cost_usd is not None:
        partial = f", {t.calls_without_cost} calls without one" if t.calls_without_cost else ""
        cost = f", ${t.cost_usd:.2f} estimated by the CLI{partial}"
    calls = "1 call" if t.calls == 1 else f"{t.calls} calls"
    return f"{t.tokens:,} tokens, {calls}, {t.seconds:.0f} s{cost}"


@app.command("config")
def config_cmd(
    role: Annotated[str | None, typer.Argument(help="compile, implement, or review")] = None,
    provider: Annotated[
        str | None, typer.Argument(help="claude, codex, offline (compile only), or unset")
    ] = None,
    model: Annotated[str | None, typer.Option("--model", "-m")] = None,
    effort: Annotated[str | None, typer.Option()] = None,
    project: Annotated[
        bool, typer.Option("--project", help="Only for this repository, instead of everywhere")
    ] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Show or set which provider, model, and effort each kind of work uses.

    `jamnik config` shows what applies here. `jamnik config implement codex -m <model>
    --effort high` sets it; `unset` in place of the provider removes it.
    """
    root = scan(repo_root).root
    if role is not None:
        if role not in config.ROLES or provider is None:
            raise typer.BadParameter("give a role (compile, implement, review) and a provider")
        scope = root if project else None
        try:
            choice = (
                None
                if provider == "unset"
                else config.Choice.model_validate(
                    {"provider": provider, "model": model, "effort": effort}
                )
            )
            config.save(scope, config.load(scope).model_copy(update={role: choice}))
        except ValueError as e:
            raise typer.BadParameter(str(e)) from e
    view = config.view(root)
    for name in config.ROLES:
        resolved: config.Resolved = getattr(view, name)
        typer.echo(f"{name:<10} {_choice_text(resolved.choice)}   ({resolved.scope})")


@app.command("limits")
def limits_cmd(
    max_tokens: Annotated[int | None, typer.Option(help="Tokens a run may process")] = None,
    max_usd: Annotated[float | None, typer.Option(help="Cost of a run (Claude Code only)")] = None,
    max_context: MaxContextOpt = None,
    unset: Annotated[bool, typer.Option("--unset", help="Remove all three limits")] = False,
    project: Annotated[
        bool, typer.Option("--project", help="Only for this repository, instead of everywhere")
    ] = False,
    repo_root: RepoOpt = Path("."),
) -> None:
    """Show or set the most any run may use. JAMNIK's proposals stay under it; a limit given for
    one run goes past it. These are JAMNIK's own limits, not your plan's."""
    root = scan(repo_root).root
    given = {"max_tokens": max_tokens, "max_usd": max_usd, "max_context": max_context}
    given = {k: v for k, v in given.items() if v is not None}
    if given or unset:
        scope = root if project else None
        saved = config.load(scope)
        try:
            caps = budget.Caps.model_validate(
                given if unset else (saved.caps or budget.Caps()).model_dump() | given
            )
        except ValueError as e:
            raise typer.BadParameter(str(e)) from e
        config.save(scope, saved.model_copy(update={"caps": caps}))
    now = config.caps(root)
    err.print(f"tokens per run: {f'{now.max_tokens:,}' if now.max_tokens else 'no limit of yours'}")
    err.print(f"cost per run:   {f'${now.max_usd:g}' if now.max_usd else 'no limit of yours'}")
    err.print(
        f"conversation:   {f'{now.max_context:,}' if now.max_context else 'no limit of yours'}"
    )
    for name in config.PROVIDERS:
        err.print(f"\n{name}")
        for hold in budget.HOLDS[name]:
            err.print(f"  {hold.limit:8} {hold.says}", soft_wrap=True, highlight=False)


@app.command("doctor")
def doctor_cmd(repo_root: RepoOpt = Path(".")) -> None:
    """Check what JAMNIK relies on here: git, agent CLIs, checks, the hook, leftover runs."""
    found = doctor.checks(scan(repo_root))
    for f in found:
        style = DOCTOR_STYLE[f.level]
        err.print(f"[{style}]{f.level:5}[/{style}] {f.name}: {f.detail}")
        if f.fix:
            err.print(f"      fix: {f.fix}", soft_wrap=True)
    raise typer.Exit(1 if any(f.level is doctor.Level.FAIL for f in found) else 0)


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
