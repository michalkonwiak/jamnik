"""Generate JAMNIK artwork. Run with Python 3 and librsvg installed."""

import subprocess
from pathlib import Path

HERE = Path(__file__).parent
INK, PAPER = "#191919", "#f7f7f7"

DOG = (
    "M2 8h6v6H2z M8 14h6v6H8z M14 20h6v6h5 Q28 25 32 25 H80 "
    "Q86 25 88 17 C90 7 96 3 104 3 Q114 3 116 13 L121 13 Q120 9 125 9 Q128 9 127 14 "
    "Q126 16 125 16 Q126 26 113 27 H108 L105 36 Q104 41 98 43 "
    "V51 Q104 51 104 57 Q104 59 102 59 H94 Q90 59 90 55 L88 43 "
    "H38 L34 51 Q40 51 40 57 Q40 59 38 59 H28 Q24 59 24 55 V42 "
    "Q18 38 21 32 H14 Z "
    "M99 10 Q96 9 94 13 L88 25 C84 35 99 39 101 29 L102 15 "
    "Q102 12 100 12 L98 28 C97 34 88 32 91 26 Z "
    "M107 13 a2.5 2.5 0 1 0 5 0 a2.5 2.5 0 1 0 -5 0 "
    "M110 19 Q116 22 121 18 Q118 25 111 22 Q109 21 110 19 Z "
    "M37 28 L44 34 L37 40 L35 38 L40 34 L35 30 Z M46 37 H55 V40 H46 Z"
)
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
    side = size - 2 * margin
    return svg(
        size,
        size,
        f'<rect x="{margin}" y="{margin}" width="{side}" height="{side}" '
        f'rx="{side * 0.225}" fill="{INK}"/>'
        + path(
            DOG, PAPER, f"translate({size / 2} {size / 2}) scale({side / 149}) translate(-64 -32)"
        ),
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


def hero(ink: str, paper: str, social: bool = False) -> str:
    scene = (
        f'<rect width="900" height="300" fill="{paper}"/>'
        f'<g transform="translate(48 98) scale(1.12)">{lockup(ink)}</g>'
        f'<text x="52" y="214" fill="{ink}" font-family="Helvetica, Arial, sans-serif" '
        'font-size="22">Check agent changes with your own tests.</text>'
        f'<g transform="translate(562 0)">{character()}</g>'
    )
    if social:
        return svg(
            1280,
            640,
            f'<rect width="1280" height="640" fill="{paper}"/>'
            f'<g transform="translate(10 110) scale(1.4)">{scene}</g>',
        )
    return svg(900, 300, scene)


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
        "hero-light.svg": hero(INK, PAPER),
        "hero-dark.svg": hero(PAPER, INK),
        "social-preview.svg": hero(PAPER, INK, social=True),
    }
    for name, text in files.items():
        (HERE / name).write_text(text)
    for name, width in [("app-icon", 1024), ("social-preview", 1280)]:
        subprocess.run(
            ["rsvg-convert", "-w", str(width), HERE / f"{name}.svg", "-o", HERE / f"{name}.png"],
            check=True,
        )


if __name__ == "__main__":
    main()
