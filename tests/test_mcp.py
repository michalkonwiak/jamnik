import asyncio
import json
from pathlib import Path
from typing import Any

from jamnik.mcp_server import server


def call(name: str, **arguments: Any) -> dict[str, Any]:
    result = asyncio.run(server.call_tool(name, arguments))
    assert not getattr(result, "is_error", False), result
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured.get("result", structured)
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


def test_the_server_offers_compile_and_verify() -> None:
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {"compile", "verify"}


def test_compile_then_verify_through_mcp(shop_git: Path) -> None:
    (shop_git / "Makefile").write_text("test:\n\ttrue\nlint:\n\tfalse\n")

    compiled = call(
        "compile", request="fix the discount rounding in apply_discount", repo=str(shop_git)
    )
    assert compiled["ready"] is True
    assert compiled["spec"]["kind"] == "bugfix"
    assert "apply_discount" in compiled["prompt"]

    bundle = call("verify", repo=str(shop_git), compile_id=compiled["compile_id"])
    assert bundle["refuted"] is True
    assert {f["id"]: f["verdict"] for f in bundle["checks"]} == {
        "DoD-test": "confirmed",
        "DoD-lint": "refuted",
    }
