"""License gate and third-party notices. See ADR 0013.

    uv run python scripts/third_party.py python            # gate the Core's runtime dependencies
    uv run python scripts/third_party.py desktop           # gate the app's dependencies, write notices
    uv run python scripts/third_party.py desktop --check   # gate, and fail if notices are stale

Every dependency that ships, in the Core wheel or in the desktop bundle, must carry a license
from ALLOWED. The desktop app bundles compiled Rust crates and JavaScript packages, so their
license texts go into desktop/THIRD-PARTY-NOTICES.md, which the bundle includes. Standard
library only, so it runs before any project environment exists.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "desktop"
NOTICES = DESKTOP / "THIRD-PARTY-NOTICES.md"
TARGET = "aarch64-apple-darwin"

# Permissive licenses, MPL-2.0 (file-level copyleft: unmodified files, source on crates.io),
# and OFL-1.1 for the bundled font. Anything else needs a decision recorded in ADR 0013.
ALLOWED = {
    "MIT",
    "MIT-0",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "0BSD",
    "Zlib",
    "Unicode-3.0",
    "Unlicense",
    "CC0-1.0",
    "BSL-1.0",
    "PSF-2.0",
    # The CPython license stack and bzip2, for the Python runtime in the desktop bundle
    # (scripts/bundle_core.py): permissive, OSI-approved, notices kept in core/NOTICES.md.
    "Python-2.0",
    "CNRI-Python",
    "bzip2-1.0.6",
    "MPL-2.0",
    "OFL-1.1",
}
# Free-text license names that Python metadata uses for the SPDX ids above.
ALIASES = {
    "MIT License": "MIT",
    "BSD License": "BSD-3-Clause",
    "BSD": "BSD-3-Clause",
    "ISC License": "ISC",
    "ISC License (ISCL)": "ISC",
    "Apache Software License": "Apache-2.0",
    "Python Software Foundation License": "PSF-2.0",
}
LICENSE_FILE = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|COPYRIGHT)([-._].*)?$", re.IGNORECASE)


def allowed(expression: str) -> bool:
    """Whether an SPDX-style expression can be satisfied with ALLOWED licenses.
    `OR` and `/` offer a choice; `AND` needs every part; parentheses group."""
    tokens = re.findall(r"\(|\)|[^\s()/]+|/", expression.replace(" WITH ", "-WITH-"))
    pos = 0

    def parse_or() -> bool:
        nonlocal pos
        ok = parse_and()
        while pos < len(tokens) and tokens[pos] in ("OR", "/"):
            pos += 1
            ok = parse_and() or ok
        return ok

    def parse_and() -> bool:
        nonlocal pos
        ok = parse_atom()
        while pos < len(tokens) and tokens[pos] == "AND":
            pos += 1
            ok = parse_atom() and ok
        return ok

    def parse_atom() -> bool:
        nonlocal pos
        token = tokens[pos]
        pos += 1
        if token == "(":
            ok = parse_or()
            pos += 1
            return ok
        return token in ALLOWED

    return bool(tokens) and parse_or()


def run(cmd: list[str], cwd: Path) -> str:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True).stdout


def python_licenses() -> dict[str, str]:
    """Runtime dependencies of the Core, as installed in the project environment."""
    export = run(
        [
            "uv",
            "export",
            "--no-dev",
            "--no-hashes",
            "--no-emit-project",
            "--format",
            "requirements-txt",
        ],
        ROOT,
    )
    names = [line.split("==")[0] for line in export.splitlines() if re.match(r"^[A-Za-z0-9]", line)]
    found: dict[str, str] = {}
    for name in names:
        try:
            meta = metadata.metadata(name)
        except metadata.PackageNotFoundError:
            # Platform-only dependency (colorama on Windows): not installed here.
            print(f"skipped, not installed on this platform: {name}")
            continue
        expression = meta.get("License-Expression") or ""
        if not expression:
            classifiers = [
                c.split(" :: ")[-1]
                for c in meta.get_all("Classifier") or []
                if c.startswith("License ::")
            ]
            words = classifiers or [meta.get("License") or ""]
            expression = " OR ".join(ALIASES.get(w.strip(), w.strip()) for w in words if w.strip())
        found[name] = expression or "UNKNOWN"
    return found


def license_texts(directory: Path) -> list[str]:
    files = sorted(p for p in directory.iterdir() if p.is_file() and LICENSE_FILE.match(p.name))
    return [p.read_text(errors="replace").strip() for p in files]


def rust_packages() -> list[tuple[str, str, str, list[str]]]:
    """Crates compiled into the app for the release target, without dev-only crates."""
    meta = json.loads(
        run(
            ["cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", TARGET],
            DESKTOP / "src-tauri",
        )
    )
    nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
    seen: set[str] = set()
    stack = [meta["resolve"]["root"]]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        for dep in nodes[node]["deps"]:
            if any(k["kind"] in (None, "build") for k in dep["dep_kinds"]):
                stack.append(dep["pkg"])
    seen.discard(meta["resolve"]["root"])
    packages = {p["id"]: p for p in meta["packages"]}
    out = []
    for pid in seen:
        p = packages[pid]
        out.append(
            (
                p["name"],
                p["version"],
                p.get("license") or "UNKNOWN",
                license_texts(Path(p["manifest_path"]).parent),
            )
        )
    return out


def npm_packages() -> list[tuple[str, str, str, list[str]]]:
    listed = json.loads(run(["pnpm", "licenses", "list", "--prod", "--json"], DESKTOP))
    out = []
    for expression, packages in listed.items():
        for p in packages:
            for version, path in zip(p["versions"], p["paths"], strict=True):
                out.append((p["name"], version, expression, license_texts(Path(path))))
    return out


def font() -> list[tuple[str, str, str, list[str]]]:
    fonts = DESKTOP / "src" / "fonts"
    return [
        (
            name,
            "font",
            "OFL-1.1",
            [(fonts / f"OFL-{name.replace(' ', '')}.txt").read_text().strip()],
        )
        for name in ("Mona Sans", "Martian Mono")
    ]


def notices(packages: list[tuple[str, str, str, list[str]]]) -> str:
    """Packages grouped by identical license text, so each text appears once."""
    groups: dict[str, list[str]] = defaultdict(list)
    missing: list[str] = []
    for name, version, expression, texts in sorted(
        set((n, v, e, tuple(t)) for n, v, e, t in packages)
    ):
        label = f"{name} {version} ({expression})"
        if texts:
            groups["\n\n".join(texts)].append(label)
        else:
            missing.append(label)
    lines = [
        "# Third-party notices",
        "",
        "The JAMNIK desktop app includes the following third-party software. This file is",
        "generated by `scripts/third_party.py desktop`; do not edit it by hand.",
        "",
        f"{len(packages)} components. The JAMNIK Core (Python) is installed separately; its",
        "dependencies ship their own license files in the Python environment.",
    ]
    for text, labels in sorted(groups.items(), key=lambda g: g[1][0].lower()):
        lines += ["", "---", "", *[f"- {label}" for label in labels], "", "```text", text, "```"]
    if missing:
        lines += [
            "",
            "---",
            "",
            "These packages publish no license file; their license is the SPDX expression shown,",
            "with the standard text of that license:",
            "",
            *[f"- {label}" for label in missing],
        ]
    return "\n".join(lines) + "\n"


def gate(found: dict[str, str]) -> list[str]:
    return [
        f"{name}: {expression}"
        for name, expression in sorted(found.items())
        if not allowed(expression)
    ]


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("python", "desktop"):
        print(__doc__)
        return 2
    if argv[0] == "python":
        bad = gate(python_licenses())
    else:
        packages = rust_packages() + npm_packages() + font()
        bad = gate({f"{n} {v}": e for n, v, e, _ in packages})
        text = notices(packages)
        if "--check" in argv:
            if not NOTICES.exists() or NOTICES.read_text() != text:
                print(
                    f"{NOTICES.relative_to(ROOT)} is stale: run `uv run python scripts/third_party.py desktop`"
                )
                return 1
        else:
            NOTICES.write_text(text)
    for line in bad:
        print(f"not allowed by ADR 0013: {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
