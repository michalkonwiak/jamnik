# 0028. The desktop shell follows a change, and the dachshund carries it

Status: accepted, 2026-12-22

## Context

The app grew from one screen to five views in a sidebar that also held the runs and the projects. Every view was a centered column of bordered blocks with an icon set, pills, and the system font. It worked, but it looked like any other tool, and three unrelated lists competed for the same strip. Changes and Pull requests opened details inside their own lists, so a long diff pushed the rest away. Leaving a view lost its state.

## Decision

1. **Navigation is the order in which a change travels:** Work, Changes, Pull requests, then Usage and Project, in the header. Runs belong to Work only. Projects moved into a switcher. ⌘1 to ⌘5 follow the same order, so the earlier ⌘1 to ⌘4 moved by one.
2. **Lists and details stand side by side**, and take turns in a narrow window.
3. **Visited views stay mounted** in React's `Activity`. Their queries stop while they are hidden.
4. **One idea carries the identity:** a dachshund as long as its work. It replaces the phase dots, the tab highlight, and the spinner.
5. **One signal color, cobalt**, for what is next, chosen, or alive. It replaces the rule that every action is grayscale. The brand artwork stays one-color.
6. **Own fonts and icons.** Mona Sans and Martian Mono (OFL-1.1) replace the system font, and glyphs on the tail's pixel grid replace lucide.
7. **Core stays as it is.** The protocol, the permissions, and what needs a confirmation did not change.

## Consequences

- Four bundled font files take 194 kB. The icon dependency is gone.
- Hidden views stay in the DOM. A test that looks for text has to ask for the visible one.
- A new view needs a place on the path. When it has none, it belongs in Project, Settings, or the command menu.
- [DESIGN.md](../DESIGN.md) holds the rules, and `qa/workspace.mjs` drives every view at the supported sizes.
