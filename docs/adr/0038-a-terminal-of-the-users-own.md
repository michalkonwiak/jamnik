# 0038. The terminal in the app is the user's, and the agent never gets it

Status: accepted, 2026-12-22. Extends [ADR 0011](0011-desktop-shell-over-a-local-core-protocol.md).

## Context

Starting a server, a migration, or one test is the most common reason to leave the app. A terminal also changes what the window can do. Until now a flaw in the page could reach allow-listed Core methods, each with its own checks. With a terminal, the page can type into a shell that has all the user's rights.

## Decision

1. **A login shell on a pseudo-terminal, run by the Tauri side** (`terminal.rs`, `portable-pty`) and drawn by xterm.js. JAMNIK Core does not know about it. No protocol method, no agent, and no MCP tool can open it, write to it, or read it.
2. **It opens on a user's action only**: `⌘J`, the button in the header, or "Open a terminal here" at a run's copy. The app never types a command into it.
3. **It is not confined, and is not presented as such.** It is the same as the user's own terminal program. The check sandbox and the agent guard do not apply to it.
4. **What stands between the page and the shell** is what kept the page clean before. The content security policy allows no script but the app's own. Everything an agent or a repository wrote is drawn as text by `Markdown.tsx`, never as HTML. xterm.js draws output as text too, and its add-ons for the clipboard and for links are left out, so a program's output cannot write to the clipboard or open a page.
5. **Nothing ends without the user knowing.** Shells go on while the dock is hidden, or another view or project is open. Closing one with a program in the foreground asks first. Quitting the app ends them all, as in any terminal.
6. **A program that prints faster than the window draws has to wait**, at 512 KB ahead.

## Consequences

- A script injected into the page would now be worth more to an attacker. A change to the content security policy, or a component that renders HTML, needs a review with this in mind.
- What is typed in a terminal is neither recorded nor sent to an agent. To show an agent some output, the user copies it.
- An agent has its own way to run commands, in its own CLI and under the guard. The two never share a shell.
