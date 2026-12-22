"""Build a self-contained Core for the desktop bundle. See ADR 0019.

    uv run python scripts/bundle_core.py          # writes build/core/

The result is a relocatable CPython from python-build-standalone with JAMNIK and its locked
runtime dependencies installed, plus NOTICES.md covering everything in it. The app starts it
as `core/python/bin/python3 -I -m jamnik serve`.

Every download is checked against the release's SHA256SUMS. License metadata comes from the
release's full archive (`PYTHON.json` and the license texts it points to), because the
install-only archive that ships carries none. Every component must pass the ADR 0013 allow
list, or the build fails. Needs `uv` and `zstd`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from third_party import ALIASES, allowed

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
CACHE = BUILD / "cache"
OUT = BUILD / "core"

# The python-build-standalone build uv itself installs for 3.13 (`uv python list --show-urls`).
RELEASE = "20261201"
PYTHON = "3.13.18"
TRIPLE = "aarch64-apple-darwin"
BASE = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/"
RUNTIME = f"cpython-{PYTHON}+{RELEASE}-{TRIPLE}-install_only_stripped.tar.gz"
FULL = f"cpython-{PYTHON}+{RELEASE}-{TRIPLE}-pgo+lto-full.tar.zst"

# Not needed by Core; removing them also removes Tcl/Tk from what ships.
PRUNE = (
    "include",
    "share",
    "lib/pkgconfig",
    "lib/itcl4.3.8",
    "lib/tcl9",
    "lib/tcl9.0",
    "lib/tk9.0",
    "lib/thread3.0.6",
    "lib/libtcl9.0.dylib",
    "lib/libtcl9tk9.0.dylib",
    "lib/python3.13/test",
    "lib/python3.13/idlelib",
    "lib/python3.13/tkinter",
    "lib/python3.13/turtledemo",
    "lib/python3.13/ensurepip",
    "lib/python3.13/lib-dynload/_tkinter.cpython-313-darwin.so",
    "lib/python3.13/curses",
    "lib/python3.13/lib-dynload/_curses.cpython-313-darwin.so",
    "lib/python3.13/lib-dynload/_curses_panel.cpython-313-darwin.so",
)
PRUNED_EXTENSIONS = {"_tkinter", "_curses", "_curses_panel"}
# The bundled pip is never used (uv installs the dependencies) and would only add surface.
PRUNE_AFTER_INSTALL = ("lib/python3.13/site-packages/pip", "bin/pip", "bin/pip3", "bin/pip3.13")

# Run inside the bundled interpreter: each installed distribution's license and texts.
DISTRIBUTIONS = r"""
import json, re
from importlib import metadata
pattern = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|COPYRIGHT|AUTHORS)([-._].*)?$", re.I)
out = []
for d in metadata.distributions():
    meta = d.metadata
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]
    texts = []
    for f in d.files or []:
        if pattern.match(f.name) or "/licenses/" in str(f):
            try:
                texts.append(f.read_text().strip())
            except (OSError, UnicodeDecodeError):
                pass
    out.append({"name": meta["Name"], "version": d.version,
                "expression": meta.get("License-Expression") or "",
                "classifiers": classifiers, "license": meta.get("License") or "",
                "texts": sorted(set(t for t in texts if t))})
print(json.dumps(out))
"""


def fetch(name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        print(f"downloading {name}")
        url = BASE + name.replace("+", "%2B")
        with urllib.request.urlopen(url, timeout=300) as response, path.open("wb") as f:
            shutil.copyfileobj(response, f)
    return path


def verify(path: Path, sums: dict[str, str]) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if sums.get(path.name) != digest:
        path.unlink()
        raise SystemExit(f"checksum mismatch for {path.name}; the download was removed")


def checksums() -> dict[str, str]:
    lines = fetch("SHA256SUMS").read_text().splitlines()
    return {name: digest for digest, name in (line.split(maxsplit=1) for line in lines if line)}


def run(cmd: list[str], **kw: object) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True, **kw).stdout  # type: ignore[call-overload]


def python_notices(full: Path) -> list[tuple[str, str, list[str]]]:
    """CPython and the libraries linked into it, from the full archive's metadata."""
    if shutil.which("zstd") is None:
        raise SystemExit("zstd is needed to read the full archive (brew install zstd)")
    with tempfile.TemporaryDirectory() as tmp:
        tar = Path(tmp) / "full.tar"
        with tar.open("wb") as f:
            subprocess.run(["zstd", "-dc", str(full)], stdout=f, check=True)
        with tarfile.open(tar) as archive:
            info = json.load(archive.extractfile("python/PYTHON.json"))  # type: ignore[arg-type]

            def texts(paths: list[str]) -> list[str]:
                out: list[str] = []
                for rel in paths:
                    member = archive.extractfile(f"python/{rel}")
                    if member is None:
                        raise SystemExit(f"the full archive lacks {rel}, named in PYTHON.json")
                    out.append(member.read().decode(errors="replace").strip())
                return out

            out = [
                (f"CPython {PYTHON}", " AND ".join(info["licenses"]), texts([info["license_path"]]))
            ]
            for name, variants in sorted(info["build_info"]["extensions"].items()):
                if name in PRUNED_EXTENSIONS:
                    continue
                for v in variants:
                    if v.get("license_public_domain"):
                        expression = "public domain"
                    elif v.get("licenses"):
                        expression = " AND ".join(v["licenses"])
                    else:
                        continue
                    links = ", ".join(sorted({link["name"] for link in v.get("links", [])}))
                    label = f"{name} ({links})" if links else name
                    out.append((label, expression, texts(v.get("license_paths") or [])))
    return out


def install(python: Path) -> None:
    """JAMNIK and exactly the locked runtime dependencies."""
    with tempfile.TemporaryDirectory() as tmp:
        requirements = Path(tmp) / "requirements.txt"
        exported = run(
            ["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project"], cwd=ROOT
        )
        requirements.write_text(exported)
        run(["uv", "build", "--wheel", "--out-dir", tmp], cwd=ROOT)
        wheel = next(Path(tmp).glob("jamnik-*.whl"))
        base = ["uv", "pip", "install", "--python", str(python), "--no-cache"]
        run([*base, "-r", str(requirements)])
        run([*base, "--no-deps", str(wheel)])


# The interpreter names stay; every other script in bin/ was generated with this machine's
# absolute path in its shebang, which breaks once the app moves and leaks the build path.
KEEP_IN_BIN = {"python", "python3", "python3.13"}

LAUNCHER = """#!/bin/sh
# JAMNIK's command line, from the Core bundled in the desktop app. It follows a symlink back
# here, so `ln -s` it into a directory on PATH.
here=$(dirname "$(readlink -f "$0")")
exec "$here/python3" -I -m jamnik "$@"
"""


def write_launcher(bin_dir: Path) -> None:
    for entry in bin_dir.iterdir():
        if entry.name not in KEEP_IN_BIN:
            entry.unlink()
    launcher = bin_dir / "jamnik"
    launcher.write_text(LAUNCHER)
    launcher.chmod(0o755)


def dependency_notices(python: Path) -> list[tuple[str, str, list[str]]]:
    out = []
    for d in json.loads(run([str(python), "-I", "-c", DISTRIBUTIONS])):
        expression = d["expression"]
        if not expression:
            words = d["classifiers"] or [d["license"]]
            expression = " OR ".join(ALIASES.get(w.strip(), w.strip()) for w in words if w.strip())
        out.append((f"{d['name']} {d['version']}", expression or "UNKNOWN", d["texts"]))
    return out


def write_notices(components: list[tuple[str, str, list[str]]]) -> None:
    lines = [
        "# Notices for the bundled Core",
        "",
        "The JAMNIK desktop app includes a Python runtime (python-build-standalone",
        f"{RELEASE}, CPython {PYTHON}) with JAMNIK's Core and its dependencies. Generated by",
        "`scripts/bundle_core.py`; do not edit by hand.",
    ]
    for label, expression, texts in components:
        lines += ["", "---", "", f"## {label}", "", f"License: {expression}"]
        for t in texts:
            lines += ["", "```text", t, "```"]
    (OUT / "NOTICES.md").write_text("\n".join(lines) + "\n")


def main() -> int:
    sums = checksums()
    runtime, full = fetch(RUNTIME), fetch(FULL)
    verify(runtime, sums)
    verify(full, sums)
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    with tarfile.open(runtime) as archive:
        archive.extractall(OUT, filter="data")
    for rel in PRUNE:
        target = OUT / "python" / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    python = OUT / "python" / "bin" / "python3"
    install(python)
    for rel in PRUNE_AFTER_INSTALL:
        target = OUT / "python" / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    site = OUT / "python/lib/python3.13/site-packages"
    for dist_info in site.glob("pip-*.dist-info"):
        shutil.rmtree(dist_info)
    # Both record the temporary wheel path on the build machine.
    for record in ("direct_url.json", "uv_cache.json"):
        for path in site.glob(f"*.dist-info/{record}"):
            path.unlink()
    write_launcher(OUT / "python" / "bin")
    components = python_notices(full) + dependency_notices(python)
    bad = [f"{label}: {e}" for label, e, _ in components if e != "public domain" and not allowed(e)]
    write_notices(components)
    version = run([str(python), "-I", "-m", "jamnik", "--version"]).strip()
    (OUT / "VERSION").write_text(version + "\n")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"{version}: {len(components)} components, {size:.0f} MB in {OUT.relative_to(ROOT)}")
    for line in bad:
        print(f"not allowed by ADR 0013: {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
