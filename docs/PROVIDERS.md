# What each agent CLI can do in JAMNIK

JAMNIK starts two agent CLIs. They are not equal, and one interface over both must not hide it. This page says what works with each and how that is known. The app shows the same limits where they matter.

**How it is known:** *real* is a session with the provider's model. *CLI* is the real CLI with a scripted model, so everything but the model is genuine. *Fake* is a script in place of the CLI: it shows what JAMNIK does, not what the CLI does. *Docs* rests on the provider's documentation.

Checked with Codex CLI 0.179.0 and Claude Code on macOS, 2026-12-22.

| | Codex | Claude Code |
| --- | --- | --- |
| Ask a question | Yes (real, in the app) | Yes (fake) |
| Make a change | Yes (real, in the app) | Yes (real, from the command line; fake in the app) |
| A further message in the same session | Yes (CLI; real for a fix turn) | Yes (real for a fix turn; otherwise fake) |
| A change that goes on from an answer's conversation | Yes, a fork (real) | No. It gets the text of the answer |
| Pictures | Yes (CLI) | No. JAMNIK cannot send them yet |
| Your skills and the project's | Found by the CLI (real) | Left out, unless you allow your own tools |
| Project instructions | `AGENTS.md` (CLI) | `CLAUDE.md` (docs) |
| Your MCP servers and CLI settings | Left out, unless you allow them | Same |
| What keeps it from reading secrets | The operating system's sandbox, tested on your machine before the first session (CLI) | Rules of the CLI (docs). Not verified by JAMNIK |
| Tokens during a turn | No, only when it ends | Yes (real) |
| A token budget inside a turn | No. A turn can go past it, and no further one starts | Yes, at the next tool result (recorded session, fake) |
| A cost limit | No, the CLI reports no cost | Yes, by the CLI's own estimate |
| Which model answered | Not reported. JAMNIK shows the one it asked for and says so | Reported |
| Plan limits | Reported by the CLI | Not reported |

A CLI that updates can change any row. `jamnik doctor` checks the flags JAMNIK passes and the sandbox. `tests/test_codex_contract.py` checks the CLI rows for Codex.
