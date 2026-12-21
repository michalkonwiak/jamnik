from pathlib import Path

from jamnik.compiler import compile_task
from jamnik.ir import FileRef, Question
from jamnik.render import Target, estimate_tokens, render
from jamnik.repo import scan


def test_request_opens_and_definition_of_done_closes_the_prompt(shop: Path) -> None:
    spec = compile_task("fix discount rounding in the cart", scan(shop), None).spec
    for target, first, last in [
        (Target.CLAUDE, "<request>", "</done>"),
        (Target.MARKDOWN, "## Request", "do not paste their output"),
    ]:
        text = render(spec, target)
        assert text.startswith(first)
        assert text.rstrip().endswith(last) or last in text.splitlines()[-1]


def test_context_is_trimmed_before_the_task_when_over_budget(shop: Path) -> None:
    spec = compile_task("fix discount rounding in the cart", scan(shop), None).spec
    big = FileRef(
        path="src/shop/cart.py", why="x", outline=tuple(f"def f{i}() :{i}" for i in range(500))
    )
    spec = spec.model_copy(update={"files": (big,) * 8})
    text = render(spec, Target.MARKDOWN, budget=400)
    assert estimate_tokens(text) <= 400
    assert "fix discount rounding in the cart" in text
    assert "def f5()" not in text


def test_open_questions_are_shown_so_the_agent_asks_first(shop: Path) -> None:
    spec = compile_task("add export", scan(shop), None).spec
    spec = spec.model_copy(
        update={"questions": (Question(id="Q1", text="CSV or JSON?", options=("CSV", "JSON")),)}
    )
    assert "Q1: CSV or JSON? Options: CSV | JSON" in render(spec, Target.CLAUDE)
