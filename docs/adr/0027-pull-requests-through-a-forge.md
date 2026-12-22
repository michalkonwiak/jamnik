# 0027. Pull requests through a forge

Status: accepted, 2026-12-22

## Context

After the push (ADR 0026) the work continues on GitHub: the pull request, its CI, and its review. JAMNIK holds something GitHub does not: which checks ran on which code, and what they could not confirm. The user should see both in one place. JAMNIK has no server, no account, and no stored credential, and that must stay true.

## Decision

1. **A `Forge` interface with one implementation.** `forge.Forge` names what the app needs: state, list, one pull request, diff, create, comment, reply, open. `GitHub` implements it with the user's `gh` CLI. `forge_for` picks the implementation from the remote's URL. Readiness, evidence, proposals, and review are outside the implementation. A GitLab remote gets "not supported yet", never a broken screen. There is no plugin system: a second forge is a second class.
2. **`gh` holds the sign-in.** JAMNIK never reads its token and never signs in for the user. When `gh` is missing or signed out, the app shows the command to run.
3. **Nothing is published on its own.** Only `pulls.create` and `pulls.comment` write to GitHub, each after a click, with exactly the text the user saw. The proposed description holds verdicts, check names, and test names, never logs or output, and the user edits it first. Findings of a model review go into the comment box only when the user adds them.
4. **JAMNIK does not merge.** The page says what stands in the way, and the merge happens on GitHub, where the branch rules are enforced.
5. **Evidence is tied to code, not to names.** A run counts as evidence for a pull request only when it was taken and its files are part of the branch's change. It is "exact" only when the tree JAMNIK verified equals the branch's tree. Otherwise the page says the code changed since.
6. **Text from a pull request is data.** Descriptions and comments render as plain text. "Prepare a fix" puts the comment into a task draft that the user reads and starts; no comment starts an agent.
7. **A model review is one call, on request, without tools.** It uses the `review` role, enters the call ledger, and refuses a diff above its size limit instead of reading part of it. Its findings are shown as an opinion and never change the readiness.

## Consequences

- Private repositories, enterprise hosts, and organization sign-in work as far as the user's `gh` does.
- The app depends on the JSON fields of `gh`. A change there breaks the view, not the checkout.
- The review sends the description and the diff to the chosen provider. Secret-looking files are left out of the diff first.
- A model review of a stranger's pull request reads text the stranger wrote. The call has no tools, so the worst result is a wrong opinion.
- Tested with a fake `gh` (`tests/gh_fake.py`, `tests/test_forge.py`). No call to GitHub and no model review has been made in a real session.
