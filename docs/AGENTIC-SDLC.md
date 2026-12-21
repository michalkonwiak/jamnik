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

The workspace test loads the production bundle in Chrome. It replaces the native picker and IPC bridge, launches Core against a temporary Git repository, and supplies a scripted Codex executable. It checks compilation, stale requests, trust, provider failure, retry, cancellation, resume, evidence, agent output, taking a file, and dropping a run. It also checks neutral surfaces and horizontal overflow. The output test appends to 10,000 rows and checks selection, wrapping, and scroll position.

## Check the native window

1. Run `pnpm tauri dev`. Use a disposable project for actions that change a checkout.
2. Check both themes at 540 × 420, either side of 850 and 1120 px, and full screen. Drag each separator. Confirm the editor keeps its text and the window controls stay accessible.
3. Navigate with the keyboard. Check focus after dismissing the command menu and each drawer. Enable Reduce Motion and repeat.
4. Compile a request. Edit it and confirm the old spec cannot start a run. Inspect the repository commands before granting trust.
5. Check interruption, resume, failure, retry, take, and drop with a test agent. Record which provider and shell you used. A scripted run does not verify a provider login.
6. For artwork changes, regenerate the assets and inspect the icon at 32 px. Refresh both README screenshots from the test project. Keep private repository details out of the images.

CI runs the workspace and output checks in the desktop job. Review the [design system](DESIGN.md) when a test fails. Fix the behavior or document the new interaction and update its test together.
