"""Generate JAMNIK artwork. Run with Python 3 and librsvg installed."""

import math
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
APP = HERE.parent.parent / "desktop/src/ui/dog-shape.ts"
INK, PAPER, COBALT = "#141416", "#f4f4f6", "#1448ff"
SKY, GROUND = "#4d7dff", "#0a2fd0"

# The head from the withers to the chest, as absolute points. The third number says how far a
# point follows the head when it bends: 0 stays with the body, 1 goes all the way.
NECK = [
    ("L", (76, 25, 0)),
    ("Q", (84.5, 25, 0.3), (86.5, 16, 1)),
    ("C", (88.2, 6.8, 1), (94, 1.8, 1), (101, 1.8, 1)),
    ("C", (107.4, 1.8, 1), (111, 5, 1), (113.2, 8.8, 1)),
    ("Q", (115.4, 11.2, 1), (119, 12, 1)),
    ("L", (121, 12.3, 1)),
    ("Q", (122, 11.7, 1), (124, 11.8, 1)),
    ("Q", (128, 12.1, 1), (128, 15.8, 1)),
    ("Q", (128, 20.4, 1), (123.4, 21, 1)),
    ("Q", (116, 22, 1), (111.5, 25.4, 1)),
    ("Q", (108.6, 27.6, 1), (107.4, 31, 0.8)),
    ("L", (105, 37.5, 0.4)),
    ("Q", (103.5, 42, 0), (98, 43, 0)),
]
# The ear hangs: its root goes with the head, its tip only half the way.
EAR = [
    ("M", (96, 5.8, 1)),
    ("C", (106, 8, 0.97), (110, 19.6, 0.79), (107, 28.2, 0.65)),
    ("C", (104.2, 36.4, 0.53), (95.8, 39.6, 0.5), (91, 35.4, 0.54)),
    ("C", (87.6, 32.2, 0.59), (87.2, 27.4, 0.67), (88.6, 20, 0.78)),
    ("C", (89.6, 27.6, 0.66), (90.6, 31, 0.61), (93.2, 32.8, 0.58)),
    ("C", (96.8, 35, 0.55), (102, 32.4, 0.59), (104, 27, 0.67)),
    ("C", (106.2, 20, 0.78), (103.8, 11, 0.92), (96, 5.8, 1)),
    ("Z",),
]
EYE = (109.9, 11.6)
EYE_RADIUS = 2.2
HINGE = (92, 34)
# How far the nose goes down to dig or to sniff, in degrees.
DOWN = 44


def turned(x: float, y: float, degrees: float) -> tuple[float, float]:
    a = math.radians(degrees)
    dx, dy = x - HINGE[0], y - HINGE[1]
    return (
        round(HINGE[0] + dx * math.cos(a) - dy * math.sin(a), 2),
        round(HINGE[1] + dx * math.sin(a) + dy * math.cos(a), 2),
    )


def bent(shape: list[tuple], degrees: float) -> str:
    parts = []
    for command, *points in shape:
        at = (turned(x, y, degrees * w) for x, y, w in points)
        parts.append(command + " ".join(f"{x:g} {y:g}" for x, y in at))
    return " ".join(parts) + " "


def eye(degrees: float) -> str:
    x, y = turned(*EYE, degrees)
    r = EYE_RADIUS
    return f"M{x - r:g} {y:g} a{r} {r} 0 1 0 {2 * r} 0 a{r} {r} 0 1 0 {-2 * r} 0 "


def dog(degrees: float = 0) -> str:
    return (
        "M2 8h6v6H2z M8 14h6v6H8z M14 20h6v6h5 Q28 25 32 25 "
        + bent(NECK, degrees)
        + "V51 Q104 51 104 57 Q104 59 102 59 H94 Q90 59 90 55 L88 43 "
        "H38 L34 51 Q40 51 40 57 Q40 59 38 59 H28 Q24 59 24 55 V42 Q18 38 21 32 H14 Z "
        + bent(EAR, degrees)
        + eye(degrees)
        + PROMPT
    )


def front(degrees: float) -> str:
    """The head and neck, which move on their own. The body behind them is a plain bar."""
    return "M76 25 " + bent(NECK, degrees) + "L84 43 Z " + bent(EAR, degrees) + eye(degrees)


PROMPT = "M37 28 L44 34 L37 40 L35 38 L40 34 L35 30 Z M46 37 H55 V40 H46 Z"
BACK = "M14 20h6v6h5 Q28 25 32 25 H64 V43 H24 V42 Q18 38 21 32 H14 Z "
DOG = dog()
LETTERS = (
    "M25 0 H39 V36 Q39 56 19 56 Q0 56 0 36 H14 Q14 44 19 44 Q25 44 25 36 Z "
    "M41 56 L59 0 H77 L95 56 H80 L77 46 H59 L56 56 Z M62 35 H74 L68 13 Z "
    "M99 56 V0 H116 L128 30 L140 0 H157 V56 H143 V23 L132 49 H124 L113 23 V56 Z "
    "M164 56 V0 H178 L199 32 V0 H213 V56 H199 L178 24 V56 Z "
    "M220 56 V0 H234 V56 Z "
    "M241 56 V0 H255 V22 L272 0 H289 L268 26 L290 56 H272 L255 31 V56 Z"
)


def path(data: str, fill: str, transform: str = "") -> str:
    return f'<path fill-rule="evenodd" fill="{fill}" transform="{transform}" d="{data}"/>'


def svg(w: int, h: int, body: str, title: str = "JAMNIK") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'
        f"<title>{title}</title>{body}</svg>\n"
    )


def lockup(ink: str) -> str:
    return path(DOG, ink) + path(LETTERS, ink, "translate(144 4)")


def tile(size: int, margin: int) -> str:
    """The head, the chest, and a body that runs out of the tile: it is longer than the icon.

    With dark icons, macOS paints a plain or a graded background black. It keeps this one,
    because the sky and the ground are two different fills.
    """
    side = size - 2 * margin
    scale = side / 78
    body = bent(NECK, 0)
    bust = (
        f"M-20 25 {body}V51 Q104 51 104 57 Q104 59 102 59 H94 Q90 59 90 55 L88 43 H-20 Z "
        + bent(EAR, 0)
        + eye(0)
    )
    return svg(
        size,
        size,
        f'<clipPath id="tile"><rect x="{margin}" y="{margin}" width="{side}" height="{side}" '
        f'rx="{side * 0.225:g}"/></clipPath><g clip-path="url(#tile)">'
        '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" '
        f'stop-color="{SKY}"/><stop offset="1" stop-color="{COBALT}"/></linearGradient>'
        f'<rect width="{size}" height="{size}" fill="url(#sky)"/>'
        f'<rect y="{margin + 67.5 * scale:g}" width="{size}" height="{size}" fill="{GROUND}"/>'
        f'<g transform="translate({margin} {margin}) scale({scale:.5g}) translate(-57.5 8.5)">'
        + path(bust, "#ffffff")
        + path(PROMPT, COBALT, "translate(26 0)")
        + "</g></g>",
    )


def character() -> str:
    engineer = (HERE / "engineer.svg").read_text()
    return (
        engineer
        + '<g transform="translate(167 217) scale(1.09)">'
        + f'<path d="{DOG}" stroke="{PAPER}" stroke-width="5" stroke-linejoin="round" fill="{PAPER}"/>'
        + path(DOG, INK)
        + "</g>"
    )


PIT = "M88 59 V63 H93 V67 H99 V71 H118 V67 H124 V63 H129 V59"
DIRT = [(112, 52, 34, -30), (116, 54, 24, -44), (110, 50, 44, -18), (120, 55, 14, -36)]
DIGGING = """
.dirt{transform:translate(calc(var(--x)*.6),var(--y))}
.paw{transform-box:fill-box;transform-origin:50% 0;animation:dig .32s linear infinite}
.head{transform-origin:92px 34px;animation:nod .64s ease-in-out infinite}
.dirt{animation:fly .64s linear infinite}
@keyframes dig{0%,100%{transform:rotate(-26deg)}50%{transform:rotate(22deg)}}
@keyframes nod{50%{transform:rotate(4deg)}}
@keyframes fly{0%{transform:none;opacity:1}50%{transform:translate(calc(var(--x)*.6),var(--y))}
90%{opacity:1}100%{transform:translate(var(--x),4px);opacity:0}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
"""


def digger(ink: str, paper: str, length: float, still: bool) -> str:
    """The dachshund at work, `length` longer than itself, its paws in the ground."""
    fore = "M88 40 V43 L90 55 Q90 59 94 59 H102 Q104 59 104 57 Q104 51 98 51 V40 Z"
    hind = "M24 42 V55 Q24 59 28 59 H38 Q40 59 40 57 Q40 51 34 51 L38 43 V42 Z"
    dirt = "".join(
        f'<rect class="dirt" x="{x + dx * 0.6 * still:g}" y="{y + dy * still}" width="4" height="4" fill="{ink}" '
        f'style="--x:{dx}px;--y:{dy}px;animation-delay:-{i * 0.16:g}s"/>'
        for i, (x, y, dx, dy) in enumerate(DIRT)
    )
    return (
        path(f"M2 8h6v6H2z M8 14h6v6H8z {BACK}{PROMPT}", ink)
        + path(hind, ink)
        + f'<rect x="63.5" y="25" width="{length + 22}" height="18" fill="{ink}"/>'
        + f'<g transform="translate({length} 0)">'
        + f'<path d="{PIT}" fill="{paper}" stroke="{ink}" stroke-width="1.2"/>'
        + f'<g class="paw">{path(fore, ink)}</g>'
        + f'<g class="paw" style="animation-delay:-.16s">{path(fore, ink)}</g>'
        + f'<g class="head">{path(front(DOWN), ink)}</g>{dirt}</g>'
    )


def scene(ink: str, paper: str, still: bool = False) -> str:
    """The wordmark above a dachshund as long as the page."""
    return (
        ("" if still else f"<style>{DIGGING}</style>")
        + f'<rect width="900" height="300" fill="{paper}"/>'
        f'<g transform="translate(48 44)">{path(LETTERS, ink)}</g>'
        f'<text x="50" y="134" fill="{ink}" font-family="Helvetica, Arial, sans-serif" '
        'font-size="20">Check agent changes with your own tests.</text>'
        f'<rect y="255.7" width="900" height="1.6" fill="{ink}"/>'
        f'<g transform="translate(48 167.5) scale(1.5)">{digger(ink, paper, 372, still)}</g>'
    )


def social() -> str:
    return svg(
        1280,
        640,
        f'<rect width="1280" height="640" fill="{COBALT}"/>'
        f'<g transform="translate(0 106) scale(1.4222)">{scene("#ffffff", COBALT, still=True)}</g>',
    )


def app_shape() -> str:
    """The same drawing for the app, cut so that the parts can move."""
    parts = {
        "BACK": BACK + PROMPT,
        "HEAD_UP": front(0).strip(),
        "HEAD_DOWN": front(DOWN).strip(),
        "PIT": PIT,
    }
    lines = [f'export const {name} =\n  "{data}";' for name, data in parts.items()]
    for name, degrees in (("EYE_UP", 0), ("EYE_DOWN", DOWN)):
        x, y = turned(*EYE, degrees)
        lines.append(f"export const {name} = [{x:g}, {y:g}] as const;")
    lines.append(f"export const EYE_RADIUS = {EYE_RADIUS};")
    return "// Generated by assets/brand/build.py.\n" + "\n".join(lines) + "\n"


def main() -> None:
    files = {
        "mark.svg": svg(128, 64, path(DOG, "currentColor")),
        "wordmark.svg": svg(290, 56, path(LETTERS, "currentColor")),
        "character.svg": svg(320, 300, character(), "Engineer and dachshund"),
        "lockup-light.svg": svg(434, 64, lockup(INK)),
        "lockup-dark.svg": svg(434, 64, lockup(PAPER)),
        "lockup-mono.svg": svg(434, 64, lockup("currentColor")),
        "app-icon.svg": tile(1024, 100),
        "favicon.svg": tile(64, 0),
        "hero-light.svg": svg(900, 300, scene(INK, PAPER)),
        "hero-dark.svg": svg(900, 300, scene("#f3f3f6", "#0b0b0c")),
        "social-preview.svg": social(),
    }
    for name, text in files.items():
        (HERE / name).write_text(text)
    APP.write_text(app_shape())
    for name, width in [("app-icon", 1024), ("social-preview", 1280)]:
        subprocess.run(
            ["rsvg-convert", "-w", str(width), HERE / f"{name}.svg", "-o", HERE / f"{name}.png"],
            check=True,
        )


if __name__ == "__main__":
    main()
