# Design system

The desktop app's visual language. Tokens live in `desktop/src/styles.css`; primitives in `desktop/src/ui/kit.tsx`. Components use the semantic token names only, never raw colors, so light and dark mode stay in step.

## Principles

1. **Evidence first.** The screen shows what Core reported: verdicts, commands, files, tokens. Nothing is decorative, and nothing implies more certainty than the data holds.
2. **Quiet by default.** Graphite neutrals carry the layout. Color appears only for intent (the accent) and for verdicts.
3. **Native feel.** System fonts, macOS window chrome, system light and dark, standard keyboard shortcuts.
4. **Every control is wired.** A control either calls Core or is disabled with the reason next to it.

## Color

| Token | Use |
|---|---|
| `canvas`, `surface`, `raised`, `sunken` | Backgrounds, from the window frame to inset wells |
| `line`, `line-strong` | Dividers and control borders |
| `ink`, `muted`, `faint` | Text: primary, secondary, metadata |
| `accent`, `accent-soft`, `accent-ink` | The primary action, focus, selection. A warm copper. |
| `confirmed`, `refuted`, `inconclusive` | Verify verdicts, and only those |
| `running` | Work in progress |

Each verdict and state color has a `-soft` background for badges. The dark palette is tuned separately, not inverted.

## Type

- Sans: the system font (SF Pro on macOS), 13 px body.
- Mono: SF Mono, for paths, commands, ids, and numbers that line up.
- Section labels: 11 px, semibold, uppercase, wide tracking, `faint`.

## Components

`Button` (primary, secondary, ghost, danger; optional shortcut hint), `Badge` and `Dot` (by tone), `Section`, `Kbd`, `Mono`, `ErrorNote`, `Empty`, `Sygnet`.

## Layout

Three columns: the sidebar (projects and runs), the work area, and an inspector (run controls, setup, usage). The window has an overlay title bar; the top 44 px of each column is a drag region.

## Motion and accessibility

- Transitions stay under 150 ms and only on color and opacity. A running state pulses. `prefers-reduced-motion` turns both off.
- Focus is always visible (a 2 px accent ring).
- Text a user may copy (specs, paths, errors, agent output) is selectable; chrome is not.
- Verdicts never rely on color alone: each badge also carries its word.

## Brand

`assets/brand/sygnet.svg` is the mark: a lowercase j. The dot stands for the request, the stem for the run, and the hook closing upward for verification. `assets/brand/app-icon.svg` places it on the macOS icon grid; `desktop/src-tauri/icons/` is generated from it with `pnpm tauri icon`. Both are in-house first drafts.
