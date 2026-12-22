"""How much JAMNIK does with a request (ADR 0037), and a conversation that goes on after a change."""

import base64
from pathlib import Path
from typing import Any

import pytest

from tests.agent_fakes import BROKEN, FIXED, Fake, cart, worktree_of
from tests.protocol_client import Client

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 20).decode()


class Talk:
    """A conversation as the app has it."""

    def __init__(self, client: Client, repo: Path) -> None:
        self.client, self.repo = client, str(repo)

    def ended(self, run_id: int) -> dict[str, Any]:
        def over() -> bool:
            run = self.client.call("runs.show", repo=self.repo, run_id=run_id)
            return run["status"] != "running" and not self.client.server._alive(run_id)  # pyright: ignore[reportPrivateUsage]

        self.client.wait(over)
        return self.client.call("runs.show", repo=self.repo, run_id=run_id)

    def say(self, text: str, help: str, **more: Any) -> dict[str, Any]:
        basis = {k: v for k, v in more.items() if k == "basis_run"}
        compiled = self.client.call("compile", repo=self.repo, request=text, help=help, **basis)
        assert compiled["ready"]
        ask = {"repo": self.repo, "compile_id": compiled["compile_id"], "help": help}
        started = self.client.call("runs.start", **ask, agent="codex", **more)
        return self.ended(started["run_id"])

    def on(self, method: str, run: dict[str, Any], **more: Any) -> dict[str, Any]:
        self.client.call(f"runs.{method}", repo=self.repo, run_id=run["id"], **more)
        return self.ended(run["id"])


@pytest.fixture
def talk(client: Client, repo: Path) -> Talk:
    return Talk(client, repo)


def test_direct_sends_the_words_alone_and_checks_nothing(
    talk: Talk, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): BROKEN + "# x\n"}, "message": "Added."})
    text = "add a comment to cart.py"

    run = talk.say(text, "direct")

    assert [c["stdin"] for c in fake.calls] == [text]
    assert run["status"] == "changed"
    assert run["bundle"] is None
    assert run["files"] == ["src/shop/cart.py"]
    assert run["exchanges"] == [{"question": text, "answer": "Added."}]
    assert (repo / "src/shop/cart.py").read_text() != BROKEN + "# x\n"


def test_checks_on_a_direct_change_run_when_asked_and_call_no_model(
    talk: Talk, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}})
    run = talk.say("fix cart.py", "direct")

    checked = talk.on("check", run)

    assert checked["status"] == "verified"
    assert checked["bundle"]["changed_files"] == ["src/shop/cart.py"]
    assert len(fake.calls) == 1
    assert talk.client.call("runs.take", repo=talk.repo, run_id=run["id"])["files"]


def test_enhance_adds_where_to_look_and_leaves_a_failed_check_to_the_user(
    talk: Talk, repo: Path, fake: Fake
) -> None:
    file = cart(worktree_of(repo))
    fake.steps({"write": {file: BROKEN + "# x\n"}}, {"write": {file: FIXED}, "message": "Now."})

    run = talk.say("fix the discount in cart.py", "enhance")

    prompt = fake.calls[0]["stdin"]
    assert "fix the discount in cart.py" in prompt
    assert "src/shop/cart.py" in prompt
    assert "Acceptance criteria" not in prompt
    assert run["status"] == "refuted"
    assert len(fake.calls) == 1, "a fix turn is the user's call"

    fixed = talk.on("reply", run)
    assert "make test" in fake.calls[1]["stdin"]
    assert fixed["status"] == "verified"
    assert fixed["exchanges"][-1] == {"question": "Fix what the checks found.", "answer": "Now."}


def test_a_message_after_a_change_goes_on_in_its_copy(talk: Talk, repo: Path, fake: Fake) -> None:
    file = cart(worktree_of(repo))
    more = str(Path(file).with_name("more.py"))
    fake.steps(
        {"write": {file: FIXED}},
        {"message": "Because."},
        {"write": {more: "x = 1\n"}, "message": "Also this."},
    )
    run = talk.say("fix cart.py", "enhance")
    assert run["status"] == "verified"

    asked = talk.on("reply", run, text="why this way?")
    assert fake.calls[1]["argv"][:2] == ["exec", "resume"]
    assert fake.calls[1]["stdin"] == "why this way?"
    assert asked["status"] == "verified", "no file changed, so the verdict stands"
    assert asked["evidence_ids"] == run["evidence_ids"]

    again = talk.on("reply", asked, text="add more.py too")
    assert again["bundle"]["changed_files"] == again["files"]
    assert again["files"] == ["src/shop/cart.py", "src/shop/more.py"]
    assert len(again["evidence_ids"]) == 2
    talk.client.call("runs.take", repo=talk.repo, run_id=run["id"])
    assert (repo / "src/shop/more.py").read_text() == "x = 1\n"
    assert (repo / "src/shop/cart.py").read_text() == FIXED


def test_a_conversation_goes_on_after_its_change_was_taken(
    talk: Talk, repo: Path, fake: Fake
) -> None:
    fake.steps({"write": {cart(worktree_of(repo)): FIXED}, "message": "Done."}, {"message": "Ok."})
    first = talk.say("fix cart.py", "direct")
    talk.client.call("runs.take", repo=talk.repo, run_id=first["id"])

    second = talk.say("what does it do now?", "direct", basis_run=first["id"])

    call = fake.calls[1]
    assert call["argv"][:2] == ["exec", "fork"]
    assert "what does it do now?" in call["stdin"]
    assert "took your change" in call["stdin"]
    assert "Change no files" in call["stdin"]
    assert second["basis"]["change"] == "taken"


def test_a_picture_goes_with_one_message(talk: Talk, client: Client, fake: Fake) -> None:
    fake.steps({"message": "A button."}, {"message": "Blue."})
    picture = client.call("attachments.add", data=PNG)["id"]

    run = talk.say("what is on this?", "direct", images=[picture])
    talk.on("reply", run, text="which color?")

    shown = [[a for a in c["argv"] if a.startswith("--image")] for c in fake.calls]
    assert len(shown[0]) == 1
    assert shown[0][0].endswith(f"/attachments/{picture}")
    assert shown[1] == []


def test_only_kept_pictures_are_sent(client: Client, repo: Path, fake: Fake) -> None:
    text = base64.b64encode(b"#!/bin/sh\n").decode()
    assert "PNG" in client.reply("attachments.add", data=text)["error"]["message"]
    done = client.call("compile", repo=str(repo), request="what is this?", help="direct")
    ask = {"repo": str(repo), "compile_id": done["compile_id"], "help": "direct"}
    for image in ("../../secret.png", "/etc/passwd", "0" * 32 + ".png"):
        error = client.reply("runs.start", **ask, agent="codex", images=[image])["error"]
        assert "not kept" in error["message"]
    kept = client.call("attachments.add", data=PNG)["id"]
    error = client.reply("runs.start", **ask, agent="claude", images=[kept])["error"]
    assert "cannot send pictures" in error["message"]
    assert fake.calls == []


@pytest.mark.parametrize(
    ("query", "first"),
    [
        ("cart", "src/shop/cart.py"),
        ("tcart", "tests/test_cart.py"),
        ("shop/au", "src/shop/auth.py"),
    ],
)
def test_a_file_is_found_by_part_of_its_name(
    client: Client, shop_git: Path, query: str, first: str
) -> None:
    assert client.call("files.search", repo=str(shop_git), query=query)[0] == first


def test_a_search_offers_no_secret_file(client: Client, shop_git: Path) -> None:
    assert client.call("files.search", repo=str(shop_git), query=".env") == []
