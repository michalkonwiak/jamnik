import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "third_party", Path(__file__).parent.parent / "scripts" / "third_party.py"
)
assert spec
assert spec.loader
third_party = importlib.util.module_from_spec(spec)
spec.loader.exec_module(third_party)


@pytest.mark.parametrize(
    ("expression", "ok"),
    [
        ("MIT", True),
        ("MIT OR Apache-2.0", True),
        ("MIT/Apache-2.0", True),
        ("GPL-3.0-only OR MIT", True),
        ("(MIT OR Apache-2.0) AND Unicode-3.0", True),
        ("BSD-3-Clause AND MIT", True),
        ("GPL-3.0-only", False),
        ("MIT AND GPL-2.0-only", False),
        ("AGPL-3.0-or-later", False),
        ("Apache-2.0 WITH LLVM-exception", False),
        ("UNKNOWN", False),
        ("", False),
    ],
)
def test_the_license_gate_reads_spdx_expressions(expression: str, ok: bool) -> None:
    assert third_party.allowed(expression) is ok
