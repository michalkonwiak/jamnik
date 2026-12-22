# Desktop design system

The editor, spec, and run evidence share one reading column. Navigation owns projects and runs. The inspector owns run settings, trust, and usage. Core supplies every phase, verdict, and command.

## Identity and color

Use the graphite dachshund and uppercase wordmark together. The tail climbs in pixel steps. The terminal prompt on the dog matches the laptop illustration. Both masks inherit the foreground tone. The welcome screen pairs them with the engineer illustration. The [artwork guide](../assets/brand/README.md) covers the source paths and icon export.

Use semantic tokens from `desktop/src/styles.css`. Components live in `desktop/src/ui/kit.tsx`.

| Role | Light | Dark |
| --- | --- | --- |
| Window and side panels | #f5f5f4 | #151515 |
| Reading column | #fdfdfc | #1b1b1b |
| Editor and menus | #ffffff | #242424 |
| Type, primary action, and mark | #191919 | #f7f7f6 |
| Selected row | #e6e6e3 | #323232 |

Use color for outcomes and operational state. Pair green, red, and muted yellow with explicit labels. Keep selection neutral. The workspace test allows at most five levels of difference between RGB channels on the main surfaces. This leaves room for warm grays.

Charts are the one exception: `--series-agent` and `--series-own` tell the agent's tokens from JAMNIK's. They were checked for color vision and contrast against the reading surface in both themes. A legend names them, and every charted total also appears in a table or as a figure.

Use the system sans at 13 px for controls and 16 px for task input. Headings use weight 600 and scale with the reading column. Use monospace for commands, paths, identifiers, and aligned values.

## First task and settings

Offer **How it works** on demand. An example fills the editor and returns focus to it. Keep the request in memory per project until the run starts or the window closes. A plan describes the last compiled text. Editing that text blocks Start until the user compiles again. Show **Run settings** alongside a ready plan when the inspector is hidden.

Keep permissions visible before trust. Collapse passed checks and surface problems first. An unavailable preferred agent requires an explicit alternative. Ask for confirmation before applying or discarding changes.

Open [Settings](../assets/screenshots/settings.png) with ⌘, and toggle navigation with ⌘B. Store appearance and new-run defaults locally. If saving fails, keep the current selection and explain its lifetime. System appearance follows macOS. Reading size changes the editor, spec, and output independently of toolbar density.

Keep reading surfaces opaque. Reserve blur for the command menu, drawers and dialogs. Use a solid surface with reduced transparency or forced colors. Respect both the system and local motion preference.

## Window behavior

The minimum window is 540 × 420 px. The 48 px toolbar reserves space for the macOS window controls when navigation closes.

| Window width | Navigation | Inspector |
| --- | --- | --- |
| Below 850 px | Modal drawer | Modal drawer |
| 850 to 1119 px | Docked | Modal drawer |
| 1120 px or more | Docked | Docked |

Drag a separator or focus it and use the left and right arrows. Double-click to reset. Navigation starts at 246 px and the inspector at 312 px. Each panel remembers its preferred width. The window limits it to keep the document usable. Each column scrolls independently.

The command menu opens with ⌘K. ⌘1 opens Changes, ⌘2 Pull requests, ⌘3 Usage, and ⌘4 Project. Use ⌘O to open a project, ⌘N for a task, and ⌘\\ for the inspector. In the editor, ⌘Enter compiles and ⌘Shift Enter starts an eligible run. Escape dismisses a drawer. Arrow keys move between enabled options in a segmented control.

## Model choice and usage

A model picker is a popover on the task editor and in Settings, Models. It lists what the installed CLIs report and says where the choice applies: this task, this project, or everywhere. A label never presents a requested model as the one that answered; it adds "requested".

Usage reads top to bottom: totals, trend, where tokens went, what each setup delivered, tasks, plan limits. One row of filters scopes everything above the limits. A count no CLI reported says "Not reported", never 0. A change against the period before appears only when that period was fully recorded.

## Changes

Changes reads as the path to a commit: agent work not taken yet, files not staged, staged files, the commit message, then Push. A file opens its diff in place, and a diff with several parts offers each one. Push always opens a dialog with the target URL and the commits. An action with no undo is not offered.

## Pull requests

A pull request opens with one answer: ready to merge, or what stands in the way. Conversation, Changes, CI, and Evidence follow as tabs. Evidence keeps two things apart: what JAMNIK verified on this Mac, and what a model thinks. Every button that publishes names where the text goes. When GitHub cannot be reached, the page shows the reason and the command that fixes it, not an empty list.

## Project

Project answers three questions about a repository, one tab each: what JAMNIK remembers, what may run, and whether it is set up. Memory lists what waits for the user first, then facts that went out of date with the reason, then the ones in use. Every change to a fact can be undone.

The project list shows a pulsing dot while a run works and otherwise the number of runs that wait to be taken or dropped. When a run ends while another app is in front, the Dock icon bounces once; Settings, Runs turns it off.

## Motion and long output

Motion for React animates dock width over 180 ms. Dragging tracks the pointer directly. A damped spring moves the selection inside each segmented control. View transitions travel 4 px. Reduced motion removes travel, repeated pulses, and spring delays.

Use `OutputRows` for line-based output. It measures wrapped rows and keeps eight extra rows on each side. Text follows appends at the bottom. Scrolling up keeps the reader in place. **Show all for selection** mounts all rows so users can copy across the visible boundary. Protocol 1.1 supplies run snapshots and check tails. Preserve those limits in UI copy.

See the [desktop verification procedure](AGENTIC-SDLC.md) before changing these behaviors.
