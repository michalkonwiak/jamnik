# Design system

The desktop app's visual language. Tokens live in `desktop/src/styles.css`; primitives in `desktop/src/ui/kit.tsx`. Components use the semantic token names only, never raw colors, so light and dark mode stay in step.

## Concept: the spec sheet

JAMNIK's product is a contract and its evidence, so the interface reads like a precise engineering document rather than a chat. Titles are set in an editorial serif; clauses carry their ids in a mono margin (`C1`, `DoD-test`, `F3`); parts are divided by hairline rules; verdicts are stamped. Light mode is warm paper, dark mode is ink-graphite, and one copper accent marks intent.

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

- Display: Instrument Serif (SIL OFL 1.1, bundled in `desktop/src/fonts/` with its license), for page titles, intents, and tallies. Never below 20 px.
- Sans: the system font (SF Pro on macOS), 13 px body.
- Mono: SF Mono, for paths, commands, ids, metadata, and numbers that line up.
- Eyebrows (section labels): mono, 10.5 px, uppercase, 0.08 em tracking, `faint`.

## Components

`Button` (primary, secondary, ghost, danger; optional shortcut hint), `Stamp` and `Dot` (by tone), `Eyebrow`, `Clause` (a titled part under a hairline), `Ledger` and `Line` (numbered clauses with the id in the margin), `Callout`, `Segmented`, `Switch`, `Kbd`, `Mono`, `Empty`, `Sygnet`. The command menu uses `cmdk` (MIT).

## Layout

Three columns: the sidebar (project, runs, projects), the work area (at most 860 px of text width), and a 300 px inspector (run controls, readiness, usage). From 1120 px wide the inspector sits beside the work; below that it slides over on demand (`⌘\`). The window has an overlay title bar; the 44 px header row is a drag region.

## Keyboard

| Keys | Action |
|---|---|
| `⌘K` | Command menu: every action, project, run, and theme |
| `⌘N` | New task |
| `⌘O` | Open a repository |
| `⌘↵` | Compile the request |
| `⌘⇧↵` | Start the run |
| `⌘\` | Toggle the inspector |

## Motion and accessibility

- Transitions stay under 150 ms on color and opacity; new content rises 4 px over 220 ms. A running state pulses. `prefers-reduced-motion` turns all of it off.
- The theme follows the system, or is set to light or dark from the command menu; the native window chrome follows it.
- Focus is always visible (a 2 px accent ring).
- Text a user may copy (specs, paths, errors, agent output) is selectable; chrome is not.
- Verdicts never rely on color alone: each badge also carries its word.

## Brand

`assets/brand/sygnet.svg` is the mark: a lowercase j. The dot stands for the request, the stem for the run, and the hook closing upward for verification. `assets/brand/app-icon.svg` places it on the macOS icon grid; `desktop/src-tauri/icons/` is generated from it with `pnpm tauri icon`. Both are in-house first drafts.
