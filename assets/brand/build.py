"""Generate every JAMNIK brand asset from one definition of the mark.

    uv run --with fonttools python assets/brand/build.py

Needs `rsvg-convert` (librsvg) for the PNGs. The wordmark is Instrument Serif (SIL OFL 1.1,
desktop/src/fonts/) converted to outlines, so no asset depends on an installed font.
Outputs land next to this file; desktop app icons are then made with `pnpm tauri icon`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).parent
FONT = HERE.parent.parent / "desktop/src/fonts/InstrumentSerif-Regular.ttf"

INK, PAPER = "#1b1a18", "#f7f5f0"
INK_DARK, PAPER_DARK = "#ecebe6", "#141517"
COPPER, COPPER_LIGHT = "#a3532a", "#e2966a"

# The mark, on a 64-unit grid: a long, low dachshund (ear, body, two short legs, raised tail)
# whose body and tail are also a check mark. Round caps and joins throughout.
MARK = (
    '<path d="M6 32.5 Q7 26 12.5 25.5 Q15.5 25.5 17.5 29 L20.5 34 Q22 36.5 25 36.5 H44 L56.5 16.5"'
    ' stroke-width="7"/>'
    '<path d="M12.5 28 Q11 33 13 37" stroke-width="3.5"/>'
    '<path d="M24.5 37 V46 M41.5 37 V46" stroke-width="5.5"/>'
)


def mark_group(color: str, transform: str = "") -> str:
    t = f' transform="{transform}"' if transform else ""
    return (
        f'<g fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round"{t}>'
        f"{MARK}</g>"
    )


def wordmark(text: str = "jamnik", tracking: float = -0.01) -> tuple[str, float, float]:
    """The word as one outlined path in font units: (path, advance width, ascent)."""
    font = TTFont(FONT)
    glyphs, cmap = font.getGlyphSet(), font.getBestCmap()
    ascent, upm = font["hhea"].ascent, font["head"].unitsPerEm
    x, parts = 0.0, []
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(glyphs)
        glyphs[name].draw(TransformPen(pen, (1, 0, 0, -1, x, ascent)))
        parts.append(pen.getCommands())
        x += glyphs[name].width + tracking * upm
    return " ".join(parts), x, ascent


def svg(w: float, h: float, body: str, title: str = "JAMNIK") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}">'
        f"<title>{title}</title>{body}</svg>\n"
    )


def lockup(ink: str, accent: str) -> str:
    path, advance, ascent = wordmark()
    scale = 0.052
    width = 70 + advance * scale + 6
    text = (
        f'<path transform="translate(70 {50 - ascent * scale:.2f}) scale({scale})" '
        f'fill="{ink}" d="{path}"/>'
    )
    return svg(width, 72, mark_group(accent, "translate(0 4)") + text)


def app_icon() -> str:
    """macOS icon grid: an 824 px body with a 100 px margin, ink ground, copper mark."""
    body = (
        '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#26272b"/><stop offset="1" stop-color="#121315"/>'
        "</linearGradient></defs>"
        '<rect x="100" y="100" width="824" height="824" rx="186" fill="url(#g)"/>'
        '<rect x="100.5" y="100.5" width="823" height="823" rx="185.5" fill="none" '
        'stroke="#fff" stroke-opacity="0.07"/>'
        + mark_group(COPPER_LIGHT, "translate(196 202) scale(10)")
    )
    return svg(1024, 1024, body, "JAMNIK app icon")


def favicon() -> str:
    style = (
        "<style>g{stroke:" + COPPER + "}"
        "@media (prefers-color-scheme: dark){g{stroke:" + COPPER_LIGHT + "}}</style>"
    )
    return svg(64, 64, style + mark_group(COPPER), "JAMNIK")


def hero(ink: str, muted: str, accent: str, rule: str) -> str:
    """The README header: lockup, one line of what it does, and a hairline."""
    path, _, ascent = wordmark()
    scale = 0.06
    text = (
        f'<path transform="translate(96 {70 - ascent * scale:.2f}) scale({scale})" '
        f'fill="{ink}" d="{path}"/>'
    )
    tagline = (
        f'<text x="2" y="138" fill="{muted}" font-family="-apple-system, Segoe UI, Helvetica, '
        f'Arial, sans-serif" font-size="19">Say what should change. See whether it did.</text>'
    )
    line = f'<path d="M2 168 H898" stroke="{rule}" stroke-width="1"/>'
    return svg(900, 172, mark_group(accent, "translate(0 6) scale(1.3)") + text + tagline + line)


def social() -> str:
    """GitHub social preview, 1280 x 640, ink ground, the lockup centered over one line."""
    path, advance, ascent = wordmark()
    mark_scale, text_scale, baseline = 2.6, 0.115, 330
    width = 64 * mark_scale + 12 + advance * text_scale
    left = (1280 - width) / 2
    text = (
        f'<path transform="translate({left + 64 * mark_scale + 12:.1f} '
        f'{baseline - ascent * text_scale:.2f}) scale({text_scale})" '
        f'fill="{INK_DARK}" d="{path}"/>'
    )
    tagline = (
        '<text x="640" y="450" text-anchor="middle" fill="#a19d95" '
        'font-family="Helvetica, Arial, sans-serif" font-size="32">'
        "Coding agents, checked by your own tests. Local-first and open source.</text>"
    )
    feet = 46 * mark_scale
    return svg(
        1280,
        640,
        f'<rect width="1280" height="640" fill="{PAPER_DARK}"/>'
        + mark_group(
            COPPER_LIGHT, f"translate({left:.1f} {baseline - feet:.1f}) scale({mark_scale})"
        )
        + text
        + tagline,
        "JAMNIK",
    )


def png(source: Path, width: int, out: Path) -> None:
    subprocess.run(["rsvg-convert", "-w", str(width), str(source), "-o", str(out)], check=True)


def main() -> None:
    files = {
        "mark.svg": svg(64, 64, mark_group("currentColor"), "JAMNIK mark"),
        "mark-copper.svg": svg(64, 64, mark_group(COPPER), "JAMNIK mark"),
        "lockup-light.svg": lockup(INK, COPPER),
        "lockup-dark.svg": lockup(INK_DARK, COPPER_LIGHT),
        "lockup-mono.svg": lockup("currentColor", "currentColor"),
        "app-icon.svg": app_icon(),
        "favicon.svg": favicon(),
        "hero-light.svg": hero(INK, "#5a564e", COPPER, "#dcd7cc"),
        "hero-dark.svg": hero(INK_DARK, "#a19d95", COPPER_LIGHT, "#34363b"),
        "social-preview.svg": social(),
    }
    for name, text in files.items():
        (HERE / name).write_text(text)
    png(HERE / "app-icon.svg", 1024, HERE / "app-icon.png")
    png(HERE / "social-preview.svg", 1280, HERE / "social-preview.png")
    print("\n".join(sorted([*files, "app-icon.png", "social-preview.png"])))


if __name__ == "__main__":
    main()
