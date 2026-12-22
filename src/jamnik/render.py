"""Render a TaskSpec as a prompt for a target agent.

Layout follows the long-context evidence (Liu et al. 2023, "Lost in the Middle"): the
request and requirements open the prompt, the checkable finish line closes it, and
reference context sits in between. Context is trimmed first when over budget.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from jamnik import policy
from jamnik.intent import READ_ONLY
from jamnik.ir import (
    AddTest,
    Answered,
    FromRepo,
    Help,
    Observe,
    RunCommand,
    Stated,
    StayIn,
    TaskSpec,
)


class Target(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"
    MARKDOWN = "markdown"


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    lines: list[str]


@dataclass(frozen=True)
class Profile:
    budget_tokens: int
    wrap: Callable[[Section], str]


def _xml(s: Section) -> str:
    return f"<{s.key}>\n" + "\n".join(s.lines) + f"\n</{s.key}>"


def _md(s: Section) -> str:
    return f"## {s.title}\n" + "\n".join(s.lines)


PROFILES: dict[Target, Profile] = {
    Target.CLAUDE: Profile(budget_tokens=3000, wrap=_xml),
    Target.CODEX: Profile(budget_tokens=3000, wrap=_md),
    Target.MARKDOWN: Profile(budget_tokens=3000, wrap=_md),
}


def estimate_tokens(text: str) -> int:
    """Rough, provider-neutral estimate: about 4 characters per token for English and code."""
    return (len(text) + 3) // 4


def _doc_title(claim: str) -> str:
    """The section heading of a doc fact, whose claim starts with `path "heading": `."""
    head = claim.split('": ', 1)[0]
    return head[head.find('"') :] + '"' if '"' in head else head


def _origin(r: object) -> str:
    match r:
        case Stated(quote=q):
            return f'(you said: "{q}")' if len(q) < 160 else "(stated in the request)"
        case FromRepo(fact=f):
            return f"(repo rule, {f})"
        case Answered(answer=a):
            return f'(your answer: "{a}")'
        case _:
            return ""


def _check(c: object) -> str:
    match c:
        case RunCommand(command=cmd):
            return f"run `{cmd}`"
        case AddTest(description=d):
            return f"add test: {d}"
        case Observe(how=h):
            return f"observe: {h}"
        case StayIn():
            return "JAMNIK checks the diff against it"
        case _:
            return ""


def _facts(spec: TaskSpec) -> list[str]:
    """The facts an agent cannot get cheaper by itself: rules and confirmed memories, and any
    fact a requirement rests on. What every agent CLI reads or finds on its own (languages, where
    the agent instructions are, uncommitted files) only made the prompt longer."""
    cited = {r.origin.fact for r in spec.requirements if isinstance(r.origin, FromRepo)}
    return [
        f"- {f.id}: rule in {_doc_title(f.claim)} [{f.source}]"
        if f.id.startswith("D")
        else f"- {f.id}: {f.claim} [{f.source}]"
        for f in spec.facts
        if not f.id.startswith("F") or f.id in cited
    ]


def _question(spec: TaskSpec, max_files: int) -> list[Section]:
    """The request in the user's words, what the reply owes, and where to start."""
    out = [
        Section("request", "Request", [spec.raw]),
        Section("task", "Task", [f"- {line}" for line in policy.contract(spec.mode)]),
    ]
    starts = [
        f"- {f.path}" + (f": {', '.join(f.outline)}" if f.outline else "")
        for f in spec.files[:max_files]
    ]
    if starts:
        out.append(
            Section(
                "start",
                "Possible starting points by word match, with line ranges; read more only as needed",
                starts,
            )
        )
    if facts := _facts(spec):
        out.append(Section("repo_facts", "Project rules that may apply", facts))
    return out


def sections(
    spec: TaskSpec, outline_lines: int, max_files: int, help: Help = Help.SPEC
) -> list[Section]:
    if spec.mode in READ_ONLY or help is Help.ENHANCE:
        return _question(spec, max_files)
    out = [Section("request", "Request", [spec.raw])]
    if spec.intent != spec.raw:
        out.append(Section("intent", "Intent", [spec.intent]))
    out.append(
        Section(
            "task",
            "Task",
            [
                f"Kind: {spec.kind}. Risk: {spec.risk}"
                + (f" ({'; '.join(spec.risk_reasons)})" if spec.risk_reasons else "")
                + "."
            ],
        )
    )
    if spec.requirements and not (
        len(spec.requirements) == 1 and spec.requirements[0].text == spec.raw
    ):
        out.append(
            Section(
                "requirements",
                "Requirements",
                [f"- {r.id}: {r.text} {_origin(r.origin)}" for r in spec.requirements],
            )
        )
    if spec.questions:
        out.append(
            Section(
                "open_questions",
                "Open questions (ask the user before acting)",
                [
                    f"- {q.id}: {q.text}"
                    + (f" Options: {' | '.join(q.options)}" if q.options else "")
                    for q in spec.questions
                ],
            )
        )
    if spec.assumptions:
        out.append(
            Section(
                "assumptions",
                "Assumptions (not confirmed by the user; flag any that look wrong)",
                [f"- {a.text} ({a.reason})" for a in spec.assumptions],
            )
        )
    if spec.out_of_scope:
        out.append(Section("out_of_scope", "Out of scope", [f"- {x}" for x in spec.out_of_scope]))
    if spec.files:
        lines: list[str] = []
        for f in spec.files[:max_files]:
            lines.append(f"- {f.path}: {f.why}")
            lines += [f"    {s}" for s in f.outline[:outline_lines]]
        out.append(Section("context", "Context (read these first)", lines))
    if facts := _facts(spec):
        out.append(Section("repo_facts", "Repository facts", facts))
    out.append(
        Section("workflow", "Workflow", [f"{i}. {s}" for i, s in enumerate(spec.workflow, 1)])
    )
    if spec.criteria:
        out.append(
            Section(
                "acceptance",
                "Acceptance criteria",
                [
                    f"- {c.id} [{', '.join(c.covers) or 'general'}]: {c.statement} -> {_check(c.check)}"
                    for c in spec.criteria
                ],
            )
        )
    out.append(Section("done", "Definition of Done", [f"- {d}" for d in spec.done]))
    return out


def render(
    spec: TaskSpec,
    target: Target = Target.MARKDOWN,
    budget: int | None = None,
    help: Help = Help.SPEC,
) -> str:
    if help is Help.DIRECT:
        return spec.raw
    profile = PROFILES[target]
    limit = budget or profile.budget_tokens
    attempts = [(12, 10), (6, 8), (3, 6), (0, 6), (0, 3), (0, 0)]
    text = ""
    for outline_lines, max_files in attempts:
        text = "\n\n".join(profile.wrap(s) for s in sections(spec, outline_lines, max_files, help))
        if estimate_tokens(text) <= limit:
            break
    return text
