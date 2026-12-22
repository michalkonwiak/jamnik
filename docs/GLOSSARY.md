# Glossary

Each term has one meaning in code and docs.

**Request.** What the user typed, verbatim. `TaskSpec.raw`.

**Compile.** Turning a request into a `TaskSpec`. A compile is offline (no model) or model-backed.

**TaskSpec.** The typed intermediate representation of one request. Defined in `ir.py`.

**Draft.** The model's proposal for a spec, before grounding. It is never shown to the agent.

**Grounding.** Checking each Draft claim against the request, the answers, and the repository. A claim that fails becomes an assumption or is dropped.

**Origin.** Where a requirement comes from: `stated` (quoted from the request), `answered` (from an answer to a compiler question), or `repo` (a repository fact).

**Requirement.** Something the work must satisfy, with an origin.

**Assumption.** Something the compiler inferred and the user has not confirmed. It is shown, never enforced.

**Question.** A blocking ambiguity. The spec is not ready until every question is answered.

**Fact.** A claim about the repository with its source (`pyproject.toml`, `Makefile:12`, `git status`).

**Doc section.** One heading and its prose from a project doc, such as `docs/pricing.md` "Young drivers". The compiler sends the sections relevant to a request as facts `D1`, `D2`, ... so business rules can ground constraints.

**Acceptance criterion.** A checkable statement with a check: a command to run, a test to add, or an observation.

**Definition of Done.** The policy-defined finish line for a task kind: criteria met with proof, repository checks passing, and a diff limited to scope.

**Diagnostic.** A compiler message with a stable code (J000 to J008) that records what grounding changed.

**Policy.** The tables in `policy.py` that decide kind, risk, workflow, and Definition of Done.

**Backend.** An agent CLI that answers the compile call (`claude` or `codex`).

**Target.** The agent a spec is rendered for (`claude`, `codex`, or `markdown`).

**Hook.** The Claude Code `UserPromptSubmit` command that compiles each prompt.

**Verdict.** The result of one verification check: `confirmed` or `refuted` from an exit code or git, or `inconclusive` with the reason a check could not decide.

**Headless run.** `jamnik run --headless`: the agent executes a spec in a git worktree, `verify` checks it, refuted checks go back to the same session, and the result is committed to the run's branch.

**Fix round.** One resumed agent turn that receives only the refuted checks (or review findings) and their output.

**Checkpoint.** The `RunState` saved after each phase of a headless run, so `--resume` continues from there.

**Memory.** A fact JAMNIK learned from the user: a `candidate` until it is confirmed, then cited in compiles as `M1`, `M2`, ....

**Stale memory.** A memory whose source file changed since it was pinned, or that names a path, command, or identifier the repository no longer has. It is left out of compiles until it is re-pinned.

**Evidence bundle.** What `jamnik verify` records: the commands it ran with exit codes and output tails, the verdicts, HEAD, and a hash of the diff.

**Workspace trust.** The user's consent for one repository: its check commands and agent configuration as they were when trusted. Nothing from an untrusted or changed repository runs (ADR 0015).

**Check sandbox.** The OS confinement a check command runs in, recorded per run as `sandbox` (`macos-seatbelt` or `none`). `none` means the check ran with the user's full permissions (ADR 0017).

**Verified tree.** The git tree of a run's worktree right after its last verification. A run commits, and `take` applies, only that tree.

**Test selection.** The test files that depend on a change, found through imports. `verify` runs them first when the full suite is slow; only their failure is final, and a pass still needs the full suite (ADR 0018).

**Bundled Core.** The Python runtime and JAMNIK Core inside the macOS app (`Resources/core`), built by `scripts/bundle_core.py`. The app uses it unless `JAMNIK_CORE` names another Core (ADR 0019).

**Verified delegation.** JAMNIK's product: a task handed to an agent comes back as a change in its own worktree, with a verdict decided by the repository's checks and the evidence, kept out of your branch until you take it (ADR 0020).

**Silent failure.** A benchmark trial that reported done while the hidden tests or the original suite failed. For a prompt-only arm, done means the agent ended with a change; for the loop, a `verified` verdict. `done_precision` is the share of done reports whose tests passed.

**Project rules.** What a repository declares in `jamnik.toml` and `verify` checks by code on every agent change: protected paths, paths that need approval, import boundaries, change-size limits, and required quality gates (`rules.py`, ADR 0021). They are read from the trusted origin repository, not from a run's worktree.

**Tests intact.** The default project rule that refutes a change which removes a test that existed before it, or adds a skip or xfail marker to one, unless the request asks for that. It catches a change that turns the suite green by weakening it.

**No-progress stop.** The end of a headless run's fix turns when the last turn changed no file, or left the same checks refuted with the same output. The run ends `refuted` instead of spending another turn.
