from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from jamnik.backends import BackendError, Usage
from jamnik.compiler import compile_task, draft_schema
from jamnik.ir import Answered, FromRepo, Kind, Risk, RunCommand, Stated
from jamnik.render import Target, render
from jamnik.repo import scan

RAW = "napraw rabat w koszyku, przy 33% zaokrągla źle. nie ruszaj API"


@dataclass
class FakeBackend:
    draft: dict[str, Any]
    name: str = "fake"
    model: str | None = None
    reasoning_effort: str | None = None
    prompts: list[str] = field(default_factory=list[str])

    def complete(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], Usage]:
        self.prompts.append(prompt)
        return self.draft, Usage(seconds=0.1)


def draft(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "intent": "Fix rounding of percentage discounts in the cart.",
        "kind": "bugfix",
        "requirements": [
            {"text": "Discounts of 33% round correctly", "quote": "przy 33% zaokrągla źle"},
            {"text": "Keep the public API unchanged", "quote": "nie ruszaj API"},
            {"text": "Round half up to the nearest cent", "quote": "round half up"},
        ],
        "constraints": [
            {"text": "Amounts stay integer cents", "fact": "F4"},
            {"text": "Made-up rule", "fact": "F99"},
        ],
        "assumptions": [],
        "questions": [],
        "criteria": [
            {
                "statement": "33% of 999 cents gives the expected total",
                "covers": [0, 2],
                "check": {"kind": "test", "detail": "test apply_discount(999, 33)"},
            },
            {
                "statement": "Suite passes",
                "covers": [1],
                "check": {"kind": "command", "detail": "uv run pytest"},
            },
            {
                "statement": "Smoke run",
                "covers": [],
                "check": {"kind": "command", "detail": "python -m shop.smoke"},
            },
        ],
        "files": [
            {"path": "src/shop/cart.py", "why": "apply_discount lives here"},
            {"path": "src/shop/pricing.py", "why": "hallucinated"},
        ],
        "out_of_scope": ["Changing the Cart API"],
    }
    return base | overrides


def test_requirement_without_a_verbatim_quote_becomes_an_assumption(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    stated = [r for r in spec.requirements if isinstance(r.origin, Stated)]
    assert [r.text for r in stated] == [
        "Discounts of 33% round correctly",
        "Keep the public API unchanged",
    ]
    assert any(a.text == "Round half up to the nearest cent" for a in spec.assumptions)
    assert "J001" in {d.code for d in spec.diagnostics}


def test_quotes_match_despite_case_and_punctuation(shop: Path) -> None:
    reqs = [{"text": "Fix it", "quote": "Napraw rabat w koszyku"}]
    spec = compile_task(RAW, scan(shop), FakeBackend(draft(requirements=reqs))).spec
    assert isinstance(spec.requirements[0].origin, Stated)


def test_constraints_must_cite_a_real_fact(shop: Path) -> None:
    repo = scan(shop)
    agents_fact = next(f.id for f in repo.facts() if f.source == "AGENTS.md")
    constraints = [
        {"text": "Amounts stay integer cents", "fact": agents_fact},
        {"text": "Made-up rule", "fact": "F99"},
    ]
    spec = compile_task(RAW, repo, FakeBackend(draft(constraints=constraints))).spec
    repo_reqs = [r for r in spec.requirements if isinstance(r.origin, FromRepo)]
    assert [r.text for r in repo_reqs] == ["Amounts stay integer cents"]
    assert "J002" in {d.code for d in spec.diagnostics}


def test_files_not_in_the_repository_are_dropped(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    assert [f.path for f in spec.files] == ["src/shop/cart.py"]
    assert spec.files[0].outline
    assert "J003" in {d.code for d in spec.diagnostics}


def test_criteria_cover_only_surviving_requirements(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    assert spec.criteria[0].covers == ("R1",)
    assert spec.criteria[1].covers == ("R2",)


def test_commands_are_marked_known_only_when_the_repo_defines_them(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    checks = [c.check for c in spec.criteria if isinstance(c.check, RunCommand)]
    assert [(c.command, c.known) for c in checks] == [
        ("uv run pytest", True),
        ("python -m shop.smoke", False),
    ]


def test_uncovered_requirement_is_reported(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft(criteria=[]))).spec
    assert sum(d.code == "J005" for d in spec.diagnostics) == 2


def test_when_nothing_is_grounded_the_request_itself_is_the_requirement(shop: Path) -> None:
    reqs = [{"text": "Invented", "quote": "something the user never wrote"}]
    spec = compile_task(RAW, scan(shop), FakeBackend(draft(requirements=reqs))).spec
    assert spec.requirements[0].id == "R0"
    assert spec.requirements[0].text == RAW


def test_answers_ground_requirements_and_close_questions(shop: Path) -> None:
    question = "Which rounding rule?"
    reqs = [{"text": "Round half up", "quote": "half up"}]
    questions = [{"text": question, "options": ["half up", "banker's"]}]
    backend = FakeBackend(draft(requirements=reqs, questions=questions))
    spec = compile_task(RAW, scan(shop), backend, {question: "half up"}).spec
    assert isinstance(spec.requirements[0].origin, Answered)
    assert spec.questions == ()
    assert "Q: Which rounding rule?\nA: half up" in backend.prompts[0]


def test_open_questions_make_the_spec_not_ready(shop: Path) -> None:
    questions = [{"text": "Which rounding rule?", "options": ["half up", "banker's"]}]
    spec = compile_task(RAW, scan(shop), FakeBackend(draft(questions=questions))).spec
    assert not spec.ready
    assert spec.questions[0].options == ("half up", "banker's")


def test_prompt_carries_request_facts_agent_docs_and_ranked_map(shop: Path) -> None:
    backend = FakeBackend(draft())
    compile_task(RAW, scan(shop), backend)
    prompt = backend.prompts[0]
    assert prompt.startswith(f"<request>\n{RAW}\n</request>")
    assert "integer cents" in prompt
    assert "src/shop/cart.py" in prompt
    assert "fake-value" not in prompt


def test_process_comes_from_policy_not_from_the_model(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    assert spec.workflow[0].startswith("Reproduce the defect")
    assert "This passes, run as one command: `uv run pytest && uv run ruff check .`." in spec.done


def test_offline_compile_points_to_the_tests_of_the_code_it_lists(shop: Path) -> None:
    (shop / "tests" / "test_checkout.py").write_text("from shop.orders import order_total_cents\n")

    spec = compile_task("zmień liczenie dostawy", scan(shop), None).spec

    why = {f.path: f.why for f in spec.files}
    assert why["tests/test_checkout.py"] == "tests src/shop/orders.py"


def test_offline_compile_uses_no_model_and_finds_context(shop: Path) -> None:
    compiled = compile_task("fix the discount rounding in cart totals", scan(shop), None)
    spec = compiled.spec
    assert compiled.usage is None
    assert spec.kind is Kind.BUGFIX
    assert spec.files[0].path == "src/shop/cart.py"
    assert "apply_discount" in " ".join(spec.files[0].outline)
    assert "tests/test_cart.py" in {f.path for f in spec.files}
    assert spec.requirements[0].text == spec.raw


@pytest.mark.parametrize(
    ("raw", "risk"),
    [
        ("rename subtotal_cents to subtotal in cart", Risk.LOW),
        ("napraw logowanie, hasło nie przechodzi", Risk.MEDIUM),
        ("add a migration that drops the legacy orders table", Risk.HIGH),
    ],
)
def test_risk_tracks_blast_radius(shop: Path, raw: str, risk: Risk) -> None:
    assert compile_task(raw, scan(shop), None).spec.risk is risk


def test_draft_schema_is_strict_everywhere() -> None:
    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert set(node["required"]) == set(node["properties"])
                assert node["additionalProperties"] is False
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    schema = draft_schema()
    walk(schema)
    assert "default" not in str(schema)


def test_requirement_text_cannot_add_values_the_user_never_gave(shop: Path) -> None:
    raw = "dodaj darmową dostawę dla dużych zamówień"
    reqs = [
        {
            "text": "Free shipping for orders over 200 PLN",
            "quote": "darmową dostawę dla dużych zamówień",
        },
        {"text": "Free shipping applies to large orders", "quote": "darmową dostawę"},
    ]
    spec = compile_task(raw, scan(shop), FakeBackend(draft(requirements=reqs, criteria=[]))).spec
    assert [r.text for r in spec.requirements if isinstance(r.origin, Stated)] == [
        "Free shipping applies to large orders"
    ]
    assert any("200" in a.text for a in spec.assumptions)
    assert "J008" in {d.code for d in spec.diagnostics}


def test_values_from_the_request_are_allowed_in_requirement_text(shop: Path) -> None:
    spec = compile_task(RAW, scan(shop), FakeBackend(draft())).spec
    assert "J008" not in {d.code for d in spec.diagnostics}


@pytest.mark.parametrize(
    "quote",
    ["a", "api", "check", "   ", "!!"],
)
def test_short_or_partial_word_quotes_do_not_ground(shop: Path, quote: str) -> None:
    raw = "make the rapid checkout faster"
    reqs = [{"text": "Delete the users table", "quote": quote}]
    spec = compile_task(raw, scan(shop), FakeBackend(draft(requirements=reqs, criteria=[]))).spec
    assert spec.requirements[0].id == "R0"


def test_a_one_word_answer_can_ground_a_requirement(shop: Path) -> None:
    question = "CSV or JSON?"
    reqs = [{"text": "Export as CSV", "quote": "CSV"}]
    backend = FakeBackend(draft(requirements=reqs, criteria=[]))
    spec = compile_task("add order export", scan(shop), backend, {question: "CSV"}).spec
    assert isinstance(spec.requirements[0].origin, Answered)


@pytest.mark.parametrize("text", ["Latency under 200ms", "Use at most 512MB", "Retry 5x"])
def test_numbers_with_units_count_as_values(shop: Path, text: str) -> None:
    raw = "make the checkout faster and more reliable"
    reqs = [{"text": text, "quote": "make the checkout faster"}]
    spec = compile_task(raw, scan(shop), FakeBackend(draft(requirements=reqs, criteria=[]))).spec
    assert "J008" in {d.code for d in spec.diagnostics}


def test_thousands_separators_do_not_count_as_new_values(shop: Path) -> None:
    raw = "limit exports to 1000 rows"
    reqs = [{"text": "Limit exports to 1,000 rows", "quote": "limit exports to 1000 rows"}]
    spec = compile_task(raw, scan(shop), FakeBackend(draft(requirements=reqs, criteria=[]))).spec
    assert "J008" not in {d.code for d in spec.diagnostics}


def test_constraints_cannot_invent_values_either(shop: Path) -> None:
    repo = scan(shop)
    fact = next(f.id for f in repo.facts() if f.source == "AGENTS.md")
    constraints = [{"text": "Timeouts must be 30 seconds", "fact": fact}]
    spec = compile_task(RAW, repo, FakeBackend(draft(constraints=constraints))).spec
    assert not any(isinstance(r.origin, FromRepo) for r in spec.requirements)
    assert "J008" in {d.code for d in spec.diagnostics}


def test_constraint_id_can_include_its_exact_source(shop: Path) -> None:
    repo = scan(shop)
    fact = next(f for f in repo.facts() if f.source == "AGENTS.md")
    valid = "Use integer cents"
    invalid = "Use floating point amounts"
    backend = FakeBackend(
        draft(
            constraints=[
                {"text": valid, "fact": f"{fact.id} ({fact.source})"},
                {"text": invalid, "fact": f"{fact.id} (docs/missing.md)"},
            ]
        )
    )
    spec = compile_task(RAW, repo, backend).spec
    constraints = [
        (r.text, r.origin.fact) for r in spec.requirements if isinstance(r.origin, FromRepo)
    ]
    assert constraints == [(valid, fact.id)]
    assert any(d.code == "J002" and invalid in d.message for d in spec.diagnostics)
    assert f"{fact.id}: {fact.claim} [{fact.source}]" in render(spec)


@pytest.mark.parametrize(
    ("command", "known"),
    [
        ("uv run pytest", True),
        ("uv run pytest tests/test_cart.py -k discount", True),
        ("uv run pytest-benchmark --wipe", False),
        ("git clean -fdx && uv run pytest", False),
        ("uv run pytest; rm -rf build", False),
    ],
)
def test_only_repository_commands_are_known(shop: Path, command: str, known: bool) -> None:
    criteria = [{"statement": "s", "covers": [0], "check": {"kind": "command", "detail": command}}]
    spec = compile_task(RAW, scan(shop), FakeBackend(draft(criteria=criteria))).spec
    check = spec.criteria[0].check
    assert isinstance(check, RunCommand)
    assert check.known is known


def test_malformed_model_output_is_a_backend_error(shop: Path) -> None:
    with pytest.raises(BackendError, match="does not match the schema"):
        compile_task(RAW, scan(shop), FakeBackend({"intent": "x"}))


def test_business_rules_from_docs_ground_constraints_and_reach_the_spec(shop: Path) -> None:
    (shop / "docs").mkdir()
    (shop / "docs" / "domain.md").write_text(
        "# Rules\n\n## Shipping\n\nOrders of 20000 cents or more ship free.\n\n"
        "## Shipping labels\n\nLabels are required within 30 days.\n"
    )
    rule = "Ship free when the subtotal is 20000 cents or more"
    backend = FakeBackend(
        draft(
            constraints=[
                {"text": rule, "fact": "D1"},
                {"text": "Ship free from 30 cents", "fact": "D1"},
            ]
        )
    )
    spec = compile_task("darmowa dostawa w order_total_cents", scan(shop), backend).spec
    assert '<domain_docs>\nD1: docs/domain.md:3 "Shipping": Orders of 20000' in backend.prompts[0]
    grounded = [
        (r.text, r.origin.fact) for r in spec.requirements if isinstance(r.origin, FromRepo)
    ]
    assert grounded == [(rule, "D1")]
    assert [(f.id, f.source) for f in spec.facts if f.id.startswith("D")] == [
        ("D1", "docs/domain.md:3")
    ]
    assert any(
        d.code == "J008" and "Ship free from 30 cents" in d.message for d in spec.diagnostics
    )
    rendered = render(spec)
    assert rule in rendered
    assert 'D1: rule in "Shipping" [docs/domain.md:3]' in rendered
    assert "Orders of 20000 cents or more ship free." not in rendered


def test_doc_sections_over_the_budget_are_listed_by_heading(shop: Path) -> None:
    (shop / "docs").mkdir()
    filler = "".join(f"## Rule {i}\n\n{'Filler text. ' * 100}\n\n" for i in range(8))
    (shop / "docs" / "domain.md").write_text(
        filler + "## Shipping\n\nShipping in order_total_cents is free from 20000.\n"
    )
    backend = FakeBackend(draft())
    compile_task("darmowa dostawa w order_total_cents", scan(shop), backend)
    prompt = backend.prompts[0]
    assert 'D1: docs/domain.md:33 "Shipping": Shipping in order_total_cents' in prompt
    assert '<doc_index>\ndocs/domain.md:21 "Rule 5"\n' in prompt
    assert 'docs/domain.md:29 "Rule 7"\n</doc_index>' in prompt


def test_oversized_doc_section_cannot_supply_a_partial_number(shop: Path) -> None:
    (shop / "docs").mkdir()
    (shop / "docs/domain.md").write_text("## Shipping\n\n" + "X" * 1491 + " limit 20000 cents\n")
    backend = FakeBackend(draft(constraints=[{"text": "Ship free from 20 cents", "fact": "D1"}]))
    spec = compile_task("fix shipping", scan(shop), backend).spec
    assert '<doc_index>\ndocs/domain.md:1 "Shipping"\n</doc_index>' in backend.prompts[0]
    assert "<domain_docs>" not in backend.prompts[0]
    assert not any(isinstance(r.origin, FromRepo) for r in spec.requirements)
    assert any(d.code == "J002" for d in spec.diagnostics)


def test_a_large_tree_is_summarized_by_directory_after_the_ranked_outlines(shop: Path) -> None:
    for i in range(300):
        d = shop / "modules" / f"pkg{i % 30}"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"module_with_a_long_name_{i}.txt").write_text("x")
    backend = FakeBackend(draft())
    compile_task("fix the discount rounding in apply_discount", scan(shop), backend)
    repo_map = backend.prompts[0].split("<repo_map>\n")[1].split("\n</repo_map>")[0]
    assert repo_map.startswith("src/shop/cart.py\n  ")
    assert "modules/pkg0/ (10 files)" in repo_map
    assert "module_with_a_long_name" not in repo_map
    assert len(repo_map) <= 16_000


def test_a_small_tree_lists_every_path(shop: Path) -> None:
    backend = FakeBackend(draft())
    compile_task("fix the discount rounding in apply_discount", scan(shop), backend)
    repo_map = backend.prompts[0].split("<repo_map>\n")[1].split("\n</repo_map>")[0]
    assert "\nsrc/shop/auth.py" in repo_map
    assert "(" not in repo_map.split("\n")[-1]


def test_offline_compile_points_to_the_business_rules_without_copying_them(shop: Path) -> None:
    (shop / "docs").mkdir()
    (shop / "docs" / "domain.md").write_text(
        "## Shipping\n\nOrders of 20000 cents or more ship free.\n\n## Unrelated\n\nNothing.\n"
    )
    spec = compile_task("darmowa dostawa w order_total_cents", scan(shop), None).spec
    assert [(f.id, f.source) for f in spec.facts if f.id.startswith("D")] == [
        ("D1", "docs/domain.md:1")
    ]
    text = render(spec, Target.CLAUDE)
    assert '- D1: rule in "Shipping" [docs/domain.md:1]' in text
    assert "20000" not in text
