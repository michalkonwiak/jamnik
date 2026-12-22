# Desktop design system

JAMNIK is a tool people keep open all day. The design has one idea, and everything else stays quiet: **a dachshund is as long as its work.** The body that stretches is the navigation mark, the progress of a run, the loader, and the welcome screen. [ADR 0028](adr/0028-desktop-shell-and-identity.md) gives the reasons.

Values live in `desktop/src/styles.css`, components in `desktop/src/ui/`. Views are in `desktop/src/app/`.

## The dachshund

`ui/Dog.tsx` cuts the brand mark behind the prompt on its flank, so the body between the halves can have any length. It never gets shorter than the original. The outlines and poses come from [`assets/brand/build.py`](../assets/brand/build.py), which also draws the logo.

Its length says how far something is. Its pose says what is happening:

| Pose | Means | Where |
| --- | --- | --- |
| Digging, earth flying | An agent writes code | Run view, Agent and Fix |
| Sniffing | Something is read or checked | Run view, Verify and Review; compiling; starting Core |
| Walking | Work goes on elsewhere | Header, Finish |
| With a bone, wagging | The result is verified | Run view |
| Asleep | Nothing to do, or nothing works | An empty request after 20 seconds; Core missing or stopped |
| Hop | You petted it | A click on any larger dog |

While an agent works, a short line stands next to the dog ("Working, digging in…"). It changes after one minute and after five. The phase list stays the plain, accessible statement of the same fact.

A pose must match a state Core reported. A bone only comes with a verified run. A failed run gets no joke. The dog is always the ink color, and has no mouth. The mark itself follows the [artwork guide](../assets/brand/README.md).

## Color

Surfaces are neutral. There is one signal color, cobalt, and it means "next, chosen, or alive": the primary action, the mark on a tab, focus, a running phase. Outcomes have their own colors and always come with a glyph and a word.

| Role | Light | Dark |
| --- | --- | --- |
| Frame (header) | `#e5e5e8` | `#0b0b0c` |
| Page | `#f4f4f6` | `#141416` |
| Menus and dialogs | `#fdfdfe` | `#212124` |
| Type | `#141416` | `#f3f3f6` |
| Signal | `#1448ff` | `#3565ff` |
| Signal as text | `#0f3ad9` | `#8fb0ff` |
| Confirmed | `#17693d` | `#63cf97` |
| Refuted | `#b01e35` | `#ff7f8e` |

The two themes are chosen separately, not inverted. Text keeps at least 4.5:1 against its surface. `qa/workspace.mjs` fails when a main surface differs by more than five levels between its RGB channels.

Charts use `--series-agent` and `--series-own` (blue and teal). They were checked for color vision and contrast on the page color of each theme. A legend names them, and every charted total also appears in a table or as a figure.

## Type

- **Mona Sans**, one variable font. Headings and figures use the `display` utility: 116% width, weight 620, tight tracking. Reading text keeps the normal width at 13 to 14 px.
- **Martian Mono** at about 11 px for code, paths, commands, identifiers, and branch names. Nothing else.
- The request is the largest thing on its page. It is set at 30 px and steps down to 21 and 16 px as it gets longer.

Both fonts ship with the app under OFL-1.1. Sentence case everywhere. No all-caps labels.

## Shape

- What you press has a stepped corner (`--stepped`), the step of the dachshund's tail. What you read has none.
- Space and a title separate the parts of a page. A line appears only where something scrolls under it, between panes, and in tables.
- No status pills, no cards around lists, no icon next to a word that already says it.
- `ui/Glyph.tsx` holds the icons, drawn on an 8 by 8 pixel grid. Add one only when a control has no room for a word.
- Translucency is for the command menu and notices, which float over content. With reduced transparency they are solid.

## Motion

`ui/motion.ts` has two springs: a stiff one for the head and a soft one for the tail. A thing that travels sets off with its leading end, and the other end follows.

| Pattern | Where |
| --- | --- |
| `Stretch`, `Runner` | Tabs, choices, the header |
| `Trail` | The hover highlight of a list runs after the pointer |
| `Inching` | Waiting for an unknown time, with a word for what is awaited |
| `carry` | A row's title moves into the heading it becomes |
| `.btn` fill | Grows from where the pointer came in |
| `.arrive` | A view comes from the side it lies on in the header |
| `.cascade` | Parts of a page appear in reading order within 90 ms |

Rules:

- The state changes first and the motion follows. Nothing waits for an animation, and input during one works.
- Animate transform and opacity. Pane width is the exception: 60 frames per second were measured in Chrome on the production build.
- Do not use the View Transitions API: its snapshots held the page still for about 100 ms.
- Reduced motion, from macOS or from Settings, removes travel, springs, and loops. States still change.

## Result first

What a run is for decides what its page shows first (ADR 0029):

| Mode | First | Then | Never |
| --- | --- | --- | --- |
| Ask, Investigate, Plan, Review | The answer, as a page to read, with its question above | A follow-up field, Copy answer, Make these changes | Phases, evidence, Take changes |
| Implement, Autopilot | What the agent says it did | Evidence and Changes; the decision at the bottom | Take changes without a change |
| Verify | The checks and their output | | A model, a decision |

A question starts in one step. A change shows its plan first. The mode is a menu next to the request: it says which one the words suggest, and choosing another is one click.

Before a run starts, the page says which code it works on and names what stays out of it. The run settings hold the limits with JAMNIK's proposal and its reasons, and what the agent can read. While an agent works, the page shows its messages and a list of what it did, as its CLI reports them, never invented progress. "Make these changes" opens the request with a line about the answer it builds on; nothing starts until the plan is accepted.

The usage panel keeps five figures apart: tokens processed and the parts they add up to, model calls, the largest context, the CLI's cost estimate, and the run's budget. The budget is always called JAMNIK's own stop.

## Layout

The header is the path of a change: **Work, Changes, Pull requests**, then **Usage** and **Project**. The project switcher stands before it and shows which other projects work or wait.

- **Work**: runs on the left (needs you, working, done), the request or the run in the middle, settings or details on the right. The decision about a run stays at the bottom of the window with the summary that supports it.
- **Changes** and **Pull requests**: a list and the detail of what is chosen in it (`Split`).
- **Usage**: one column, figures first.
- **Project**: sections on the left, the section on the right.

A view keeps its scroll, tab, and selection while you are elsewhere. Each project remembers its open run.

| Window width | Runs | Details | Lists and their detail |
| --- | --- | --- | --- |
| Below 850 px | Drawer | Drawer | Take turns, with a way back |
| 850 to 1119 px | Docked | Drawer | Side by side |
| 1120 px or more | Docked | Docked | Side by side |

The smallest window is 540 × 420 px. Panes resize by dragging or with the arrow keys on the separator; a double-click resets them. Each remembers its width.

## Keyboard

| Key | Does |
| --- | --- |
| ⌘1 to ⌘5 | Work, Changes, Pull requests, Usage, Project |
| ⌘N, ⌘O | New task, open a repository |
| ⌘K | Search and commands |
| ⌘Enter, ⌘Shift Enter | Ask or compile, start the run |
| ⌘B, ⌘\ | Runs, details |
| ↑ ↓ | Move in a list; in Changes and History this also opens the row |
| ⌘, | Settings |

A context menu repeats what the page already offers and is never the only way. Focus is always visible.

## Copy and honesty

- Folded by default: what only the agent reads (files, facts, the Definition of Done), passed checks, check output. Never folded: open questions, assumptions, failures, permissions before trust.
- A model the CLI did not report back is shown as "requested". A number no CLI reported says "Not reported", never 0.
- What JAMNIK verified and what a model thinks are separate sections.
- A button that publishes names where the text goes. Push shows the target URL and the commits first. An action with no undo is not offered, or asks first.
- An agent's reply is rendered from Markdown to elements, never as HTML. Its links show their address and do not open; its images are not loaded.
- An empty view says what will appear there and how. An unavailable one gives the reason and the command that fixes it.
- A run that ends out of sight raises a notice that leads to it. When another app is in front, the Dock icon bounces once; Settings, Runs turns that off.

## Long output

Use `OutputRows` for line-based output. It measures wrapped rows and keeps eight extra rows on each side. Text follows appends at the bottom. Scrolling up keeps the reader in place. **Show all for selection** mounts all rows so users can copy across the visible boundary.

See the [desktop verification procedure](AGENTIC-SDLC.md) before changing these behaviors.
