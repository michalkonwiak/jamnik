import json
import subprocess
import sys
from pathlib import Path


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
