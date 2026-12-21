"""An in-process client for the Core protocol, as the desktop shell speaks it over stdio."""

import io
import json
import time
from typing import Any

from jamnik import runtime


class Client:
    """Drives a Server in-process the way the desktop shell does over stdio."""

    def __init__(self, poll: float = 0.05) -> None:
        self.out = io.StringIO()
        self.server = runtime.Server(self.out, poll=poll)
        self.next_id = 0

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def send(self, raw: str) -> dict[str, Any]:
        self.server.handle(raw)
        return self.lines()[-1]

    def reply(self, method: str, **params: Any) -> dict[str, Any]:
        self.next_id += 1
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.server.handle(json.dumps(request))
        return next(m for m in self.lines() if m.get("id") == self.next_id)

    def call(self, method: str, **params: Any) -> Any:
        reply = self.reply(method, **params)
        assert "error" not in reply, reply
        return reply["result"]

    def events(self) -> list[dict[str, Any]]:
        return [m["params"] for m in self.lines() if m.get("method") == "run.event"]

    def wait(self, check: Any, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.05)
        raise AssertionError(f"timed out; output so far:\n{self.out.getvalue()[-2000:]}")
