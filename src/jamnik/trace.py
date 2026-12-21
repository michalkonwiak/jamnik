"""Phase spans for headless runs, written as JSON lines in OpenTelemetry's span shape.

One file per run under `$JAMNIK_HOME/traces`. The fields follow the OTLP JSON span names
(`traceId`, `spanId`, `startTimeUnixNano`, ...) so a collector or a script can load them,
but nothing is exported over the network.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from jamnik import store


def trace_path(run_id: int) -> Path:
    path = store.db_path().parent / "traces" / f"run-{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class Tracer:
    def __init__(self, run_id: int) -> None:
        self.path = trace_path(run_id)
        # The trace id is derived from the run id, so a resumed run continues the same trace.
        self.trace_id = f"{run_id:032x}"

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Generator[dict[str, Any]]:
        """Time a phase. Attributes set on the yielded dict are recorded when it ends."""
        attrs: dict[str, Any] = dict(attributes)
        start = time.time_ns()
        status = "OK"
        try:
            yield attrs
        except BaseException:
            status = "ERROR"
            raise
        finally:
            record = {
                "traceId": self.trace_id,
                "spanId": secrets.token_hex(8),
                "name": name,
                "startTimeUnixNano": start,
                "endTimeUnixNano": time.time_ns(),
                "status": status,
                "attributes": attrs,
            }
            with self.path.open("a") as f:
                f.write(json.dumps(record, default=str) + "\n")
