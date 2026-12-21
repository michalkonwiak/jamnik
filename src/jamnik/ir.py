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
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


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

    @property
    def ready(self) -> bool:
        return not self.questions and not any(
            d.severity is Severity.ERROR for d in self.diagnostics
        )
