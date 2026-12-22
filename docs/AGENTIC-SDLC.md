# Verify a desktop change

Use this procedure when an agent changes the desktop UI, brand, or interaction model. Record the user action, the observed result, and any untested paths in the handoff.

## Run the regression checks

Install Chrome, uv, pnpm, and the macOS development tools. Run these commands from the repository root.

```sh
uv sync --locked
uv run pytest
cd desktop
pnpm install --frozen-lockfile
pnpm test
pnpm test:output
pnpm build
SHOTS="$(mktemp -d)"
export SHOTS
pnpm test:workspace
open "$SHOTS"
```

The workspace test loads the production bundle in Chrome. It replaces the native picker and IPC bridge, launches Core against a temporary Git repository, and supplies a scripted Codex executable. It checks compilation, stale requests, trust, provider failure, retry, cancellation, resume, evidence, taking a file, and dropping a run; a question with its answer and follow-up, a change that turns out empty, the checks alone, and a run stopped at its budget that goes on. It also checks neutral surfaces and horizontal overflow. The output test appends to 10,000 rows and checks selection, wrapping, and scroll position.

## Check the native window

1. Run `pnpm tauri dev`. Use a disposable project for actions that change a checkout.
2. Check both themes at 540 × 420, either side of 850 and 1120 px, and full screen. Drag each separator. Confirm the editor keeps its text and the window controls stay accessible.
3. Navigate with the keyboard. Check focus after dismissing the command menu and each drawer. Enable Reduce Motion and repeat.
4. Compile a request. Edit it and confirm the old spec cannot start a run. Inspect the repository commands before granting trust.
5. Check interruption, resume, failure, retry, take, and drop with a test agent. Record which provider and shell you used. A scripted run does not verify a provider login.
6. For artwork changes, regenerate the assets and inspect the icon at 32 px. Refresh the README screenshots with `SCALE=2 SHOTS=<folder> pnpm test:workspace`. Keep private repository details out of the images.

## Settings and first-run regression checks

- From a fresh profile, open the guide, dismiss it, then use an example at 540 × 420. Compile with the keyboard and reach Start through the inspector. Switch between a run and the editor to check draft recovery.
- Change the theme, reading size, motion and run defaults. Reload, verify persistence and reset each group independently. With storage blocked, change the theme and check the warning.
- Choose an unavailable agent and verify that the app asks for another choice. Check diagnostics again. Cancel each confirmation before testing its effect in the disposable repository.
- Capture the workspace with `SHOTS=/tmp/jamnik-shots pnpm test:workspace` after building the frontend. Review the screenshots alongside keyboard and pointer checks in the macOS window.

CI runs the workspace and output checks in the desktop job. Review the [design system](DESIGN.md) when a test fails. Fix the behavior or document the new interaction and update its test together.
