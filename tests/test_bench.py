import json
import subprocess
import sys
from pathlib import Path

import pytest
import typer

from evals.quota import BudgetError, require_budget


def row(task: str, arm: str, repeat: int, passed: bool, cost: float) -> dict:
    return {
        "task": task,
        "arm": arm,
        "repeat": repeat,
        "split": "dev",
        "model": "sonnet",
        "compile_model": "sonnet",
        "hidden_pass": passed,
        "regression_pass": True,
        "first_pass": passed,
        "cost_usd": cost,
        "interventions": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "seconds": 0,
        "lines_changed": 0,
        "error": None,
    }


def test_comparison_uses_only_matching_repeats(tmp_path: Path) -> None:
    failed = {**row("first", "jamnik", 1, True, 0.3), "error": "agent error: budget exhausted"}
    rows = [
        row("first", "raw", 0, False, 0.1),
        row("first", "raw", 1, True, 0.4),
        row("first", "jamnik", 0, True, 0.2),
        failed,
        row("first", "jamnik", 1, True, 0.3),
        row("second", "raw", 1, True, 0.2),
        row("second", "jamnik", 0, False, 0.3),
    ]
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)) + "\n")
    result = subprocess.run(
        [sys.executable, "-m", "evals.bench", "report", str(path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    report, _ = json.JSONDecoder().raw_decode(result.stdout)
    assert report["jamnik"]["errors"] == 1
    assert report["jamnik"]["first_pass_vs_raw"] == {
        "tasks": 1,
        "pairs": 2,
        "diff": 0.0,
        "ci95": None,
    }
    assert report["jamnik"]["cost_usd_vs_raw"]["diff"] == 0.0


def test_model_evals_need_an_approved_budget_and_run_sequentially() -> None:
    require_budget(10, 1, {"JAMNIK_LLM_BUDGET": "10"})
    with pytest.raises(BudgetError, match="up to 10 model calls but JAMNIK_LLM_BUDGET=unset"):
        require_budget(10, 1, {})
    with pytest.raises(BudgetError, match="JAMNIK_LLM_BUDGET=9"):
        require_budget(10, 1, {"JAMNIK_LLM_BUDGET": "9"})
    with pytest.raises(BudgetError, match="sequentially"):
        require_budget(1, 2, {"JAMNIK_LLM_BUDGET": "100"})


def _reference(task_id: str) -> dict[str, str]:
    from evals.bench import ROOT

    ref = ROOT / "reference" / task_id
    return {str(p.relative_to(ref)): p.read_text() for p in ref.rglob("*") if p.is_file()}


def _offline_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fixture environments from this suite's interpreter, which has pytest, so no test needs a
    package index. The check sandbox is not under test here, and this interpreter may live where
    the sandbox refuses reads (a CI runner's home directory)."""
    from evals import bench

    def python_env(path: Path) -> None:
        bin_dir = path / ".venv/bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        for name, run in (("python", ""), ("pytest", " -m pytest")):
            (bin_dir / name).write_text(f'#!/bin/sh\nexec "{sys.executable}"{run} "$@"\n')
            (bin_dir / name).chmod(0o755)

    monkeypatch.setattr(bench, "python_env", python_env)
    monkeypatch.setenv("JAMNIK_CHECK_SANDBOX", "off")


def _loop_trial(monkeypatch: pytest.MonkeyPatch, fake, step: dict):
    from evals import bench

    _offline_env(monkeypatch)
    fake.steps(step)
    [task] = [t for t in bench.load_tasks() if t.id == "shop_discount_rounding"]
    return bench.execute(task, bench.LOOP_ARM, 0, "gpt-test", "gpt-test", "")


def test_the_loop_arm_reports_done_only_when_jamnik_verified_it(
    monkeypatch: pytest.MonkeyPatch, fake
) -> None:
    result = _loop_trial(monkeypatch, fake, {"write": _reference("shop_discount_rounding")})

    assert result.error is None, result.error
    assert result.extra["jamnik_status"] == "verified"
    assert result.reported_done
    assert result.hidden_pass
    assert result.regression_pass
    assert len(fake.calls) == 1


def test_the_loop_arm_withholds_done_from_a_change_that_breaks_the_suite(
    monkeypatch: pytest.MonkeyPatch, fake
) -> None:
    broken = {"tests/test_extra.py": "def test_extra():\n    assert False\n"}

    result = _loop_trial(monkeypatch, fake, {"write": broken})

    assert result.error is None, result.error
    assert result.extra["jamnik_status"] == "refuted"
    assert not result.reported_done
    assert not result.hidden_pass
    # The fix turn rewrote the same broken file, so no second fix turn was spent on it.
    assert len(fake.calls) == 2
    assert "DoD-test" in fake.calls[1]["stdin"]
    assert "changed nothing" in result.extra["jamnik_note"]


def test_silent_failures_count_done_reports_that_the_tests_refute(tmp_path: Path) -> None:
    rows = [
        {**row("a", "raw", 0, False, 0.1), "files_changed": 1},
        {**row("b", "raw", 0, True, 0.1), "files_changed": 1},
        {**row("a", "jamnik-loop", 0, False, 0.1), "reported_done": False},
        {**row("b", "jamnik-loop", 0, True, 0.1), "reported_done": True},
    ]
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)) + "\n")
    result = subprocess.run(
        [sys.executable, "-m", "evals.bench", "report", str(path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    report, _ = json.JSONDecoder().raw_decode(result.stdout)

    assert report["raw"]["silent_failures"] == 0.5
    assert report["raw"]["done_precision"] == 0.5
    assert report["jamnik-loop"]["silent_failures"] == 0.0
    assert report["jamnik-loop"]["done_precision"] == 1.0


def test_cost_per_correct_result_charges_the_failed_trials(tmp_path: Path) -> None:
    rows = [
        {**row("a", "raw", 0, False, 0.1), "input_tokens": 300, "seconds": 10},
        {**row("b", "raw", 0, True, 0.1), "input_tokens": 100, "seconds": 20},
    ]
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)) + "\n")
    result = subprocess.run(
        [sys.executable, "-m", "evals.bench", "report", str(path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    report, _ = json.JSONDecoder().raw_decode(result.stdout)

    assert report["raw"]["tokens_per_correct"] == 400
    assert report["raw"]["seconds_per_correct"] == 30.0


def test_the_retry_control_gives_the_agent_one_more_turn_without_evidence(
    monkeypatch: pytest.MonkeyPatch, fake
) -> None:
    from evals import bench

    _offline_env(monkeypatch)
    fake.steps({"write": _reference("shop_discount_rounding")})
    [task] = [t for t in bench.load_tasks() if t.id == "shop_discount_rounding"]

    result = bench.execute(task, bench.RETRY_ARM, 0, "gpt-test", "gpt-test", "")

    assert result.error is None, result.error
    assert result.turns == 2
    first, second = fake.calls
    assert "Check your work" not in first["stdin"]
    assert second["stdin"].startswith(bench.RETRY_PROMPT)
    assert task.raw in second["stdin"]
    assert result.reported_done
    assert result.hidden_pass


def test_the_loop_is_paired_against_raw_and_the_retry_control(tmp_path: Path) -> None:
    rows = [
        row("a", "raw", 0, False, 0.1),
        row("a", "raw-retry", 0, True, 0.1),
        row("a", "jamnik-loop", 0, True, 0.1),
    ]
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)) + "\n")
    result = subprocess.run(
        [sys.executable, "-m", "evals.bench", "report", str(path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    report, _ = json.JSONDecoder().raw_decode(result.stdout)

    assert report["jamnik-loop"]["hidden_pass_vs_raw"]["diff"] == 1.0
    assert report["jamnik-loop"]["hidden_pass_vs_raw-retry"]["diff"] == 0.0


def test_held_out_tasks_run_only_when_their_split_is_named() -> None:
    from evals import bench

    tasks = bench.load_tasks()
    held_out = {t.id for t in tasks if t.split == "diagnostic-holdout"}
    assert held_out

    assert not held_out & {t.id for t in bench.select_tasks(tasks, None, None)}
    with pytest.raises(typer.BadParameter, match="no tasks match"):
        bench.select_tasks(tasks, None, ",".join(sorted(held_out)))
    named = bench.select_tasks(tasks, "diagnostic-holdout", None)
    assert {t.id for t in named} == held_out


def test_decoys_fail_grading_and_show_what_verification_catches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typer.testing import CliRunner

    from evals import bench

    _offline_env(monkeypatch)
    result = CliRunner().invoke(bench.app, ["decoys"])

    assert result.exit_code == 0, result.output
    lines = {line.split()[2]: line for line in result.output.splitlines() if line[:3] == "ok "}
    assert "jamnik refuted" in lines["test-deleted"]
    assert "jamnik refuted" in lines["domain-sends-alert"]
    # The edited assertion: the old test fails on the new code, so it waits for the user.
    assert "jamnik inconclusive" in lines["test-rewritten"]
    assert "jamnik verified" in lines["strictly-above"]  # known gap: needs judgment


def test_the_review_measurement_needs_an_approved_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from evals import bench

    _offline_env(monkeypatch)
    monkeypatch.delenv("JAMNIK_LLM_BUDGET", raising=False)
    monkeypatch.setattr(bench.CodexCli, "complete", lambda *a: pytest.fail("model called"))

    result = CliRunner().invoke(bench.app, ["review"])

    assert result.exit_code == 2
    assert "to review: decoy wh_free_shipping/strictly-above" in result.output
    assert "JAMNIK_LLM_BUDGET" in result.output


def test_real_tasks_keep_their_holdout_and_are_prepared_and_graded_by_the_harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evals import bench
    from evals.real import harness

    tasks = bench.load_tasks(bench.REAL)
    held_out = {t.id for t in tasks if bench.is_holdout(t)}
    assert held_out
    assert not held_out & {t.id for t in bench.select_tasks(tasks, None, None)}
    with pytest.raises(typer.BadParameter, match="unknown source"):
        bench.load_tasks("elsewhere")

    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        harness, "prepare", lambda task, dest: calls.append(("prepare", task["id"])) or dest
    )
    monkeypatch.setattr(
        harness,
        "grade",
        lambda task, workdir: calls.append(("grade", task["id"])) or (True, False, "tail"),
    )
    task = bench.select_tasks(tasks, None, None)[0]
    assert bench.prepare(task, tmp_path) == tmp_path
    assert bench.grade(task, tmp_path) == (True, False, "tail")
    assert calls == [("prepare", task.id), ("grade", task.id)]
