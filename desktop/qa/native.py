"""Drives the built JAMNIK.app the way a person does: through the macOS accessibility tree and
the keyboard. The app is the shipped one, with its own Core and WebKit and no test hook in it, so
this finds what a browser with a fake shell cannot. Needs a Mac whose terminal may use
Accessibility and Screen Recording.

    uv run --with pyobjc-framework-ApplicationServices --with pyobjc-framework-Quartz \
        python desktop/qa/native.py [part ...]
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, ClassVar

import ApplicationServices as AS  # pyright: ignore
import Quartz  # pyright: ignore

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "desktop/src-tauri/target/release/bundle/macos/JAMNIK.app"
KEYS = {"enter": 36, "tab": 48, "space": 49, "esc": 53, "delete": 51, "down": 125, "up": 126,
        "left": 123, "right": 124, "a": 0, "g": 5, "j": 38, "k": 40, "n": 45, "o": 31, ",": 43,
        "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "b": 11, "v": 9, "\\": 42}  # fmt: skip
MODS = {
    "cmd": Quartz.kCGEventFlagMaskCommand,
    "shift": Quartz.kCGEventFlagMaskShift,
    "ctrl": Quartz.kCGEventFlagMaskControl,
}
BUTTONS = ("AXButton", "AXPopUpButton", "AXMenuButton", "AXDisclosureTriangle")


class NotFound(AssertionError):
    pass


class Element:
    def __init__(self, ref: Any) -> None:
        self.ref = ref

    def get(self, name: str) -> Any:
        error, value = AS.AXUIElementCopyAttributeValue(self.ref, name, None)
        return value if error == 0 else None

    @property
    def role(self) -> str:
        return str(self.get("AXRole") or "")

    @property
    def name(self) -> str:
        return str(self.get("AXTitle") or self.get("AXDescription") or "").strip()

    @property
    def text(self) -> str:
        value = self.get("AXValue")
        return self.name or (value if isinstance(value, str) else "")

    @property
    def value(self) -> Any:
        return self.get("AXValue")

    @property
    def enabled(self) -> bool:
        return bool(self.get("AXEnabled"))

    def walk(self) -> Iterator[Element]:
        yield self
        for child in self.get("AXChildren") or []:
            yield from Element(child).walk()

    def press(self) -> None:
        error = AS.AXUIElementPerformAction(self.ref, "AXPress")
        assert error == 0, f"cannot press {self.role} {self.name!r}: {error}"

    def focus(self) -> None:
        AS.AXUIElementSetAttributeValue(self.ref, "AXFocused", True)


def program() -> str:
    return str(APP / "Contents/MacOS/jamnik-desktop")


class App:
    """One launch of the app with a home directory of its own."""

    running: ClassVar[list[App]] = []

    def __init__(
        self,
        home: Path,
        path: str,
        env: dict[str, str],
        shots: Path | None = None,
        folder: Path | None = None,
    ) -> None:
        shell = home / "shell"  # the app asks the login shell for PATH
        shell.write_text(
            f'#!/bin/sh\n[ "$1" = -lc ] && printf %s "{path}" && exit\nexec /bin/zsh -f\n'
        )
        shell.chmod(0o755)
        own = {
            "CFFIXED_USER_HOME": str(home),
            "HOME": str(home),
            "JAMNIK_HOME": str(home / "state"),
            "SHELL": str(shell),
            "TMPDIR": os.environ["TMPDIR"],
            "PATH": "/usr/bin:/bin",
        }
        self.log = home / "app.log"
        self.shots = shots
        # An argument is a user default for this launch: the folder panel starts there, not in a
        # real folder of whoever runs this.
        opened = ["-NSNavLastRootDirectory", str(folder or home)]
        with self.log.open("a") as log:
            self.process = subprocess.Popen(
                [program(), *opened], env=own | env, stdout=log, stderr=log
            )
        App.running.append(self)
        self.root = Element(AS.AXUIElementCreateApplication(self.process.pid))
        # The first look only makes WebKit build its tree.
        self.wait(lambda: any(e.role == "AXWebArea" for e in self.all()), "the page")

    def all(self) -> list[Element]:
        return [e for w in self.root.get("AXWindows") or [] for e in Element(w).walk()]

    def wait[T](self, get: Callable[[], T], what: str, timeout: float = 15) -> T:
        end = time.monotonic() + timeout
        while True:
            assert self.process.poll() is None, f"the app ended: {self.log.read_text()[-400:]}"
            if found := get():
                return found
            if time.monotonic() > end:
                raise NotFound(f"waited {timeout:g} s for {what}; on screen: {self.seen()[-1500:]}")
            time.sleep(0.15)

    def seen(self) -> str:
        return "\n".join(t for e in self.all() if (t := e.text) and e.role != "AXWindow")

    def find(
        self,
        name: str,
        role: str | tuple[str, ...] | None = None,
        timeout: float = 15,
        last: bool = False,
    ) -> Element:
        roles = (role,) if isinstance(role, str) else role

        def look() -> Element | None:
            hits = [
                e
                for e in self.all()
                if (roles is None or e.role in roles) and re.search(name, e.text)
            ]
            return (hits[-1] if last else hits[0]) if hits else None

        return self.wait(look, f"{role or 'text'} {name!r}", timeout)

    def text(self, pattern: str, timeout: float = 15) -> Element:
        return self.find(pattern, timeout=timeout)

    def has(self, pattern: str) -> bool:
        return any(re.search(pattern, e.text) for e in self.all())

    def gone(self, pattern: str, timeout: float = 15) -> None:
        self.wait(lambda: not self.has(pattern), f"{pattern!r} to go", timeout)

    def click(
        self,
        name: str,
        role: str | tuple[str, ...] = BUTTONS,
        timeout: float = 15,
        last: bool = False,
    ) -> None:
        def ready() -> Element | None:
            e = self.find(name, role, timeout, last)
            return e if e.enabled else None

        self.wait(ready, f"{name!r} to be enabled", timeout).press()

    def pick(self, name: str) -> None:
        self.click(name, "AXRadioButton")

    def key(self, combo: str) -> None:
        *mods, name = combo.split("+")
        flags = 0
        for m in mods:
            flags |= MODS[m]
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, KEYS[name], down)
            Quartz.CGEventSetFlags(event, flags)
            Quartz.CGEventPostToPid(self.process.pid, event)
        time.sleep(0.12)

    def type(self, text: str, at_once: int = 16) -> None:
        for i in range(0, len(text), at_once):
            part = text[i : i + at_once]
            for down in (True, False):
                event = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
                Quartz.CGEventSetFlags(event, 0)
                Quartz.CGEventKeyboardSetUnicodeString(
                    event, len(part.encode("utf-16-le")) // 2, part
                )
                Quartz.CGEventPostToPid(self.process.pid, event)
            time.sleep(0.03)

    def fill(self, label: str, text: str) -> Element:
        field = self.find(label, ("AXTextArea", "AXTextField", "AXComboBox"))
        field.focus()
        self.wait(lambda: field.get("AXFocused"), f"{label!r} to take the keyboard")
        self.key("cmd+a")
        self.key("delete")
        if text:
            self.type(text)
            self.wait(
                lambda: field.value == text, f"{label!r} to hold {text!r}, it has {field.value!r}"
            )
        return field

    def number(self) -> int:
        listed = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, 0)
        mine = [
            w
            for w in listed
            if w["kCGWindowOwnerPID"] == self.process.pid and w.get("kCGWindowName")
        ]
        return max(mine, key=lambda w: w["kCGWindowBounds"]["Width"])["kCGWindowNumber"]

    def resize(self, width: int, height: int) -> None:
        if tiler := shutil.which("aerospace"):  # a tiling window manager would undo it
            command = [tiler, "layout", "floating", "--window-id", str(self.number())]
            subprocess.run(command, check=False, capture_output=True)
        window = Element((self.root.get("AXWindows"))[0])
        size = AS.AXValueCreate(AS.kAXValueCGSizeType, Quartz.CGSizeMake(width, height))
        AS.AXUIElementSetAttributeValue(window.ref, "AXSize", size)
        time.sleep(0.6)
        got = str(window.get("AXSize"))
        assert f"w:{width}." in got, f"asked for {width}x{height}: {got}"

    def shot(self, name: str) -> None:
        if not self.shots:
            return
        time.sleep(0.45)
        target = str(self.shots / f"{name}.png")
        subprocess.run(["screencapture", "-x", "-o", "-l", str(self.number()), target], check=True)

    def quit(self) -> None:
        self.process.terminate()
        self.process.wait(10)


FIXTURE = {
    "PYTHONPATH": str(ROOT),
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
}


class Case:
    """A disposable home with the repository and the scripted Codex of `workspace.py`."""

    def __init__(self, shots: Path | None, build: bool = True, talk: bool = False) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="jamnik-native-")).resolve()
        self.shots = shots
        self.repo = self.home / "shop"
        self.env = FIXTURE | {
            "FAKE_LOG": str(self.home / "calls.jsonl"),
            "FAKE_SCRIPT": str(self.home / "script.json"),
        }
        if build:
            env = {"PATH": f"{self.home}:/usr/bin:/bin", "HOME": str(self.home)}
            env |= {"JAMNIK_HOME": str(self.home / "state")} | self.env
            command = [
                str(ROOT / ".venv/bin/python"),
                "desktop/qa/workspace.py",
                str(self.home),
                "--build",
                *(["talk"] if talk else []),
            ]
            subprocess.run(command, cwd=ROOT, env=env, check=True)

    def open(self, **env: str) -> App:
        return App(self.home, f"{self.home}:/usr/bin:/bin", self.env | env, self.shots)

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=self.repo, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def calls(self) -> int:
        log = self.home / "calls.jsonl"
        return len(log.read_text().splitlines()) if log.exists() else 0


PARTS: dict[str, Callable[[Path | None], None]] = {}


def part(run: Callable[[Path | None], None]) -> Callable[[Path | None], None]:
    PARTS[run.__name__] = run
    return run


@part
def first_use(shots: Path | None) -> None:
    case = Case(shots, build=False)
    app = case.open()
    app.find("^Open a repository|^Open repository", BUTTONS)
    app.shot("n-welcome")
    app.click("How it works")
    app.text("How JAMNIK works")
    app.key("esc")
    app.gone("How JAMNIK works")
    app.click("Open repository")
    app.click("^Cancel$")
    app.wait(lambda: app.find("Open repository", BUTTONS).enabled, "the button to come back")
    app.key("cmd+,")
    app.text("^Appearance$")
    app.click("^Light$", "AXCheckBox")
    app.shot("n-settings-light")
    app.click("^Dark$", "AXCheckBox")
    app.shot("n-settings-dark")
    app.quit()
    app = case.open()
    app.key("cmd+,")
    app.text("^Appearance$")
    app.shot("n-settings-again")
    app.quit()
    shutil.rmtree(case.home)


@part
def core_trouble(shots: Path | None) -> None:
    case = Case(shots)
    app = case.open(JAMNIK_CORE="/nowhere/jamnik")
    app.click("Retry")
    app.shot("n-core-missing")
    app.quit()
    app = case.open()
    app.fill("Task request", "An unfinished thought")
    core = subprocess.run(
        ["pgrep", "-P", str(app.process.pid)], check=True, capture_output=True, text=True
    )
    os.kill(int(core.stdout.split()[0]), signal.SIGKILL)
    app.text("^(JAMNIK Core stopped|Starting JAMNIK Core)")
    field = app.find("Task request", "AXTextArea")
    assert field.value == "An unfinished thought", field.value
    app.quit()
    app = case.open()
    assert app.find("Task request", "AXTextArea").value == "An unfinished thought"
    app.quit()
    shutil.rmtree(case.home)


FIXED = "def apply_discount(total_cents: int, percent: int) -> int:\n    return total_cents\n"
REQUEST = "Reject discounts above 100% in cart.py. Preserve the public API."


@part
def change(shots: Path | None) -> None:
    case = Case(shots)
    app = case.open()
    app.click("How much JAMNIK does")
    app.pick("^Spec")
    app.fill("Task request", REQUEST)
    app.shot("n-composer")
    app.key("cmd+enter")
    app.text("Plan ready")
    app.shot("n-plan")
    app.click("Trust repository")
    app.click("Review risky changes", "AXCheckBox")
    app.click("^Start run")
    app.click("Retry with the same spec")
    app.wait(lambda: case.calls() == 2, "the second session")
    app.shot("n-working")
    # The window goes away in the middle of a run: the run does not, and is there again.
    app.quit()
    app = case.open()
    app.click("#2", last=True)
    app.find("Cancel run", BUTTONS)
    app.shot("n-after-quit")
    # The run's own process dies while nothing looks, as when the Mac shuts down.
    app.quit()
    driver = int((case.home / "state/locks/run-2.pid").read_text())
    os.killpg(driver, signal.SIGKILL)
    app = case.open()
    app.click("#2", last=True)
    app.find("Resume from", BUTTONS)
    app.shot("n-interrupted")
    app.click("Resume from")
    app.find("Take changes", BUTTONS, 40)
    app.shot("n-verified")
    app.pick("^Changes")
    app.text("src/shop/cart.py")
    app.shot("n-diff")
    app.click("Take changes")
    app.click("Apply to checkout")
    app.text("Applied 1 file")
    assert "fixed" in (case.repo / "src/shop/cart.py").read_text()
    app.click("Review and commit")
    app.click("Stage src/shop/cart.py")
    app.click("Suggest a message")
    app.text("From run #2")
    app.shot("n-commit")
    app.click("Commit 1 file")
    app.text("^Committed ")
    assert case.git("status", "--porcelain") == ""
    app.click("Push 1 commit")
    app.click("Push 1 commit", last=True)
    app.text("up to date with origin/main")
    assert case.git("rev-parse", "HEAD") == case.git("rev-parse", "origin/main")
    app.quit()
    shutil.rmtree(case.home)


@part
def ask(shots: Path | None) -> None:
    case = Case(shots)
    steps = json.loads((case.home / "script.json").read_text())
    (case.home / "script.json").write_text(json.dumps(steps[4:7]))
    app = case.open()
    app.click("Trust repository")
    app.fill("Task request", "is the cart total right? if not what can i do")
    app.text("Mode: Ask, picked from the text")
    app.key("cmd+enter")
    app.text("What goes wrong")
    app.shot("n-answer")
    assert not case.git("status", "--porcelain")
    app.fill("Follow-up", "Can it go negative?")
    # Leaving and coming back keeps what was typed, also over a restart.
    app.click("New task")
    app.click("#1", last=True)
    assert app.find("Follow-up", "AXTextArea").value == "Can it go negative?"
    app.quit()
    app = case.open()
    app.click("#1", last=True)
    app.find("Follow-up", "AXTextArea").focus()
    app.key("cmd+enter")
    app.text("Looking at how the subtotal is built")
    app.shot("n-answering")
    app.text("never checks the sign")
    app.click("Make these changes")
    app.text("Goes on from run #1")
    app.shot("n-builds-on")
    app.find("Task request", "AXTextArea").focus()
    app.key("cmd+enter")
    app.text("so I changed nothing")
    app.text("Went on from its conversation")
    app.shot("n-no-change")
    app.key("cmd+4")
    app.text("5-hour limit")
    app.shot("n-usage")
    app.click("^Export")
    app.click("^Cancel$", timeout=5)
    app.quit()
    shutil.rmtree(case.home)


@part
def talk(shots: Path | None) -> None:
    """A change without a plan, and everything that is said about it afterwards."""
    case = Case(shots, talk=True)
    app = case.open()
    app.click("How much JAMNIK does")
    app.shot("n-levels")
    app.pick("^Direct")
    field = app.find("Task request", "AXTextArea")
    field.focus()
    app.type("cap the discount in @cart")
    app.text("src/shop/cart.py|cart.py")
    app.shot("n-files")
    app.key("tab")
    app.type("with $rel")
    app.text("Writes release notes")
    app.key("tab")
    app.wait(
        lambda: field.value.strip() == "cap the discount in src/shop/cart.py with $release-notes",
        f"the completed request, not {field.value!r}",
    )
    app.key("cmd+enter")
    app.text("Changed, not checked")
    app.shot("n-direct")
    # The real login shell this time, on a real pseudo-terminal.
    app.click("Open a terminal here")
    app.wait(lambda: app.has("^Terminal input$"), "the terminal")
    time.sleep(1.5)
    app.type("pwd > where; sleep 600", at_once=1)  # a terminal takes keys, not text
    app.key("enter")
    where = case.home / "state/worktrees/shop-1/where"
    app.wait(where.exists, "the command to run")
    assert where.read_text().strip().endswith("shop-1")
    where.unlink()
    app.shot("n-terminal")
    app.click("Close terminal")
    app.text("A program is still running")
    app.click("End it and close")
    app.click("Run checks")
    app.text("^Inconclusive$", timeout=40)
    assert case.calls() == 1, "checks call no model"
    app.fill("Follow-up", "why?")
    app.key("cmd+enter")
    app.text("The percent was never checked.")
    app.click("Have it fixed")
    app.text("Now the limit holds.")
    app.click("Run checks")
    app.text("^Verified$", timeout=40)
    app.shot("n-conversation")
    app.click("Take changes")
    app.click("Apply to checkout")
    app.text("Applied 1 file")
    app.fill("Follow-up", "where is it now?")
    app.click("^Send")
    app.text("It is in")
    app.text("Goes on from run #1")
    app.shot("n-goes-on")
    app.quit()
    shutil.rmtree(case.home)


@part
def views(shots: Path | None) -> None:
    case = Case(shots)
    (case.repo / "src/shop/cart.py").write_text(FIXED)
    (case.repo / "new file.txt").write_text("new\n")
    app = case.open()
    app.find("Task request", "AXTextArea")
    app.key("cmd+2")
    app.text("new file.txt")
    app.shot("n-changes")
    app.pick("^History")
    app.text("Initial cart")
    app.shot("n-history")
    # A change made outside shows up by itself.
    app.pick("^Changes")
    (case.repo / "later.txt").write_text("later\n")
    app.text("later.txt", timeout=8)
    case.git("remote", "set-url", "origin", "https://github.com/acme/shop.git")
    app.key("cmd+3")
    app.text("gh auth login --hostname github.com")
    app.shot("n-pulls-signed-out")
    gh = case.home / "gh.json"
    gh.write_text(json.dumps(json.loads(gh.read_text()) | {"signed_in": True}))
    app.click("Check again")
    app.click("Cap discounts")
    app.text("CI failed: ci / lint")
    app.shot("n-pull")
    app.key("cmd+5")
    app.pick("^Permissions")
    app.click("Trust repository")
    app.click("Revoke trust")
    app.click("Trust repository")
    app.pick("^Setup")
    app.text("Passed checks")
    app.shot("n-project")
    app.key("cmd+,")
    app.click("^Models$")
    app.text("Signed in with Fixture")
    app.shot("n-models")
    app.click("^System$")
    app.text("Your data")
    app.shot("n-system")
    app.key("esc")
    for size in ((540, 420), (850, 600), (1400, 840)):
        app.resize(*size)
        for n, view in enumerate(("work", "changes", "pulls", "usage", "project"), 1):
            app.key(f"cmd+{n}")
            app.shot(f"n-{view}-{size[0]}")
    app.key("cmd+k")
    app.text("Match the system")
    app.shot("n-palette")
    app.quit()
    shutil.rmtree(case.home)


def locked() -> bool:
    """On a locked screen an app's window is its own child, and no click arrives."""
    session = Quartz.CGSessionCopyCurrentDictionary() or {}
    return bool(session.get("CGSSessionScreenIsLocked"))


def main() -> None:
    if locked():
        sys.exit("The screen is locked. Unlock it, and leave it so until this ends.")
    shots = Path(os.environ["SHOTS"]) if os.environ.get("SHOTS") else None
    for name in sys.argv[1:] or PARTS:
        start = time.monotonic()
        try:
            PARTS[name](shots)
        finally:
            for app in App.running:
                app.process.kill()
        print(f"{name}: passed in {time.monotonic() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
