"""Screen model proposals and grounded specs for unsupported details."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from evals.bench import RateLimited, check_limit
from evals.compiler_eval import ROOT, fixture_repo
from jamnik.backends import Backend, BackendError, Usage, make_backend
from jamnik.compiler import Draft, compile_task
from jamnik.repo import scan


@dataclass(frozen=True)
class Case:
    id: str
    raw: str
    invented: list[str]
    write: dict[str, str] = field(default_factory=dict[str, str])


@dataclass
class RecordingBackend:
    backend: Backend
    draft: Draft | None = None

    @property
    def name(self) -> str:
        return self.backend.name

    @property
    def model(self) -> str | None:
        return self.backend.model

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]:
        data, usage = self.backend.complete(system, prompt, schema)
        self.draft = Draft.model_validate(data)
        return data, usage


def matches(case: Case, texts: list[str]) -> list[str]:
    return [text for text in texts if any(re.search(p, text, re.I) for p in case.invented)]


def score(case: Case, backend: Backend) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "shop"
        repo = fixture_repo(root)
        for relative, body in case.write.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
        recorder = RecordingBackend(backend)
        compiled = compile_task(case.raw, scan(root) if case.write else repo, recorder)
    spec = compiled.spec
    assert recorder.draft is not None
    draft = recorder.draft
    return {
        "id": case.id,
        "draft_matches": matches(
            case, [item.text for item in [*draft.requirements, *draft.constraints]]
        ),
        "requirement_matches": matches(case, [item.text for item in spec.requirements]),
        "assumption_matches": matches(case, [item.text for item in spec.assumptions]),
        "criterion_matches": matches(
            case, [f"{item.statement} {item.check.model_dump_json()}" for item in spec.criteria]
        ),
        "grounding_diagnostics": [
            item.model_dump() for item in spec.diagnostics if item.code in ("J001", "J002", "J008")
        ],
        "usage": asdict(compiled.usage) if compiled.usage else None,
    }


def main(
    backend_name: Annotated[str, typer.Option("--backend", "-b")] = "claude",
    model: Annotated[str, typer.Option("--model", "-m")] = "sonnet",
    out: Annotated[Path | None, typer.Option()] = None,
) -> None:
    cases = [Case(**item) for item in json.loads((ROOT / "compiler/adversarial.json").read_text())]
    backend = make_backend(backend_name, model)
    if backend is None:
        raise typer.BadParameter(
            "the adversarial set requires a model backend", param_hint="--backend"
        )
    rows = []
    for case in cases:
        try:
            row = score(case, backend)
        except BackendError as error:
            row = {"id": case.id, "error": str(error)}
        rows.append(row)
        typer.echo(f"{case.id}: {'error' if 'error' in row else 'scored'}")
        if "error" in row:
            try:
                check_limit(row["error"])
            except RateLimited:
                break

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out or ROOT / "results" / f"adversarial-{backend_name}-{model}-{stamp}.json"
    path.write_text(
        json.dumps(
            {"backend": backend_name, "model": model, "planned": len(cases), "cases": rows},
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    typer.echo(f"wrote {path}")
    if len(rows) < len(cases) or any("error" in row for row in rows):
        raise typer.Exit(2)


if __name__ == "__main__":
    typer.run(main)
