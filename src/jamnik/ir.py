"""TaskSpec: the typed intermediate representation of one engineering request.

Invariants the types enforce:
- A requirement always carries its origin. There is no "inferred" origin: anything the
  compiler guessed is an Assumption, so invented business requirements cannot be
  represented as requirements.
- Questions are blocking by construction. A non-blocking ambiguity is an Assumption
  that records the default taken.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Kind(StrEnum):
    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    PERFORMANCE = "performance"
    MIGRATION = "migration"
    TEST = "test"
    DOCS = "docs"
    REVIEW = "review"
    INVESTIGATE = "investigate"
    CHORE = "chore"


class Mode(StrEnum):
    """What the user wants back, which decides the workflow (`intent.route`, ADR 0029)."""

    ASK = "ask"  # an answer
    INVESTIGATE = "investigate"  # findings about the repository, with evidence
    PLAN = "plan"  # steps to a change, not the change
    REVIEW = "review"  # an assessment of code or of a change
    IMPLEMENT = "implement"  # a change, checked
    VERIFY = "verify"  # the repository's checks on the tree as it is; no model
    AUTOPILOT = "autopilot"  # a change with the most checking; only the user picks it


class Risk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Fact(Model):
    """A claim about the repository with the place it was read from."""

    id: str
    claim: str
    source: str


class Stated(Model):
    kind: Literal["stated"] = "stated"
    quote: str


class FromRepo(Model):
    kind: Literal["repo"] = "repo"
    fact: str


class Answered(Model):
    kind: Literal["answered"] = "answered"
    question: str
    answer: str


Origin = Annotated[Stated | FromRepo | Answered, Field(discriminator="kind")]


class Requirement(Model):
    id: str
    text: str
    origin: Origin


class Assumption(Model):
    text: str
    reason: str


class Question(Model):
    id: str
    text: str
    options: tuple[str, ...] = ()


class RunCommand(Model):
    kind: Literal["command"] = "command"
    command: str
    known: bool


class AddTest(Model):
    kind: Literal["test"] = "test"
    description: str


class Observe(Model):
    kind: Literal["observe"] = "observe"
    how: str


class StayIn(Model):
    """Limits the user stated on what may change, checked against the diff. Empty `allowed`
    means any path not otherwise excluded."""

    kind: Literal["scope"] = "scope"
    allowed: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()
    keep_tests: bool = False


Check = Annotated[RunCommand | AddTest | Observe | StayIn, Field(discriminator="kind")]


class Criterion(Model):
    id: str
    statement: str
    covers: tuple[str, ...]
    check: Check


class FileRef(Model):
    path: str
    why: str
    outline: tuple[str, ...] = ()


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class Diagnostic(Model):
    code: str
    severity: Severity
    message: str


class Help(StrEnum):
    """How much JAMNIK does with a request before and after the agent (ADR 0037). None of the
    levels calls a model that the user did not choose."""

    DIRECT = "direct"  # the user's words as they are; no checks unless asked for
    ENHANCE = "enhance"  # the words, where to look, and the project's rules; checks afterwards
    SPEC = "spec"  # a specification to approve first, with acceptance criteria


class TaskSpec(Model):
    raw: str
    intent: str
    kind: Kind
    risk: Risk
    risk_reasons: tuple[str, ...]
    requirements: tuple[Requirement, ...]
    assumptions: tuple[Assumption, ...]
    questions: tuple[Question, ...]
    criteria: tuple[Criterion, ...]
    out_of_scope: tuple[str, ...]
    files: tuple[FileRef, ...]
    facts: tuple[Fact, ...]
    workflow: tuple[str, ...]
    done: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    mode: Mode = Mode.IMPLEMENT
    mode_reason: str = ""

    @model_validator(mode="before")
    @classmethod
    def _specs_from_before_modes(cls, data: Any) -> Any:
        """Specs stored before modes existed: their kind says whether they were read-only."""
        if isinstance(data, dict) and "mode" not in data:
            stored = cast(dict[str, Any], data)
            by_kind = {"investigate": Mode.INVESTIGATE, "review": Mode.REVIEW}
            return {**stored, "mode": by_kind.get(str(stored.get("kind")), Mode.IMPLEMENT)}
        return data  # pyright: ignore[reportUnknownVariableType]

    @property
    def ready(self) -> bool:
        return not self.questions and not any(
            d.severity is Severity.ERROR for d in self.diagnostics
        )
