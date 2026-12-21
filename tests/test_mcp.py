import asyncio
import json
from pathlib import Path
from typing import Any

from jamnik import memory, trust
from jamnik.mcp_server import server
from jamnik.repo import scan


def call(name: str, **arguments: Any) -> dict[str, Any]:
    result = asyncio.run(server.call_tool(name, arguments))
    assert not getattr(result, "is_error", False), result
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured.get("result", structured)
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


def test_the_server_offers_compile_verify_and_remember() -> None:
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {"compile", "verify", "remember"}


def test_a_remembered_fact_reaches_compiles_only_after_the_user_confirms(shop: Path) -> None:
    claim = "Wholesale orders never get the loyalty discount"
    request = "add a wholesale order discount"

    suggested = call("remember", claim=claim, repo=str(shop))
    assert suggested["status"] == "candidate"
    assert suggested["confirm_with"] == f"jamnik memory confirm {suggested['id']}"
    facts = [f["claim"] for f in call("compile", request=request, repo=str(shop))["spec"]["facts"]]
    assert claim not in facts

    memory.confirm(scan(shop), suggested["id"])
    facts = [f["claim"] for f in call("compile", request=request, repo=str(shop))["spec"]["facts"]]
    assert claim in facts


def test_remember_refuses_credentials(shop: Path) -> None:
    refused = call("remember", claim="The API key is sk-abcdef1234567890abcdef", repo=str(shop))
    assert "error" in refused


def test_compile_then_verify_through_mcp(shop_git: Path) -> None:
    (shop_git / "Makefile").write_text("test:\n\ttrue\nlint:\n\tfalse\n")
    trust.grant(scan(shop_git))  # new check commands need trust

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
