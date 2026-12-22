# Provider and legal compliance

This document records how JAMNIK uses Claude Code, Codex, MCP, and its dependencies. For each finding it gives the source, the date the source was checked, what the code does, and how the code enforces it.

**This is an engineering audit, not legal advice.** It does not claim that JAMNIK complies with any law or contract. It shows which obligations the project identified and what the code does about each one. Some findings are marked **needs interpretation**: those need a lawyer, and some need an answer from the provider, before anyone relies on them, especially before commercial use.

Audit date: **2026-12-21**. Provider terms change without notice. Check this document again before each release, and before any change in how JAMNIK is distributed or paid for.

## How to read the findings

Each finding has one type:

| Type | Meaning |
| --- | --- |
| **Law** | A requirement in statute or regulation, such as the EU GDPR, AI Act, or Cyber Resilience Act, or copyright law through a license. |
| **Terms** | A requirement in a provider's terms, usage policy, or official product documentation that the user or the project agrees to. |
| **Security** | A recommendation from provider documentation or good practice. Not legally binding. |
| **Needs interpretation** | The sources do not settle the question. A lawyer has to decide, and for some questions the provider has to answer. |

Each finding also has one status:

| Status | Meaning |
| --- | --- |
| **Met, enforced** | The code meets the finding and a test fails if it stops meeting it. |
| **Met by design** | The architecture meets the finding, but no test checks it automatically. |
| **Partial** | Some of it is met. The rest is listed as a residual risk. |
| **Open** | Not met yet. An action is listed. |
| **Not applicable** | JAMNIK does not use the feature today. The rule for adopting it is stated. |

## What JAMNIK does with providers

These facts come from the code. Other findings refer back to them.

- JAMNIK runs the user's own `claude` and `codex` binaries, as installed, through `subprocess` (`src/jamnik/agents.py`, `src/jamnik/backends.py`). It never bundles, downloads, modifies, or wraps them.
- The CLI signs in through its own flow, before JAMNIK runs it. JAMNIK has no login screen and never asks for a key. It never reads, writes, copies, or forwards `~/.codex/auth.json`, `~/.claude/.credentials.json`, the macOS Keychain, or any token.
- Each child process gets the user's environment, plus `JAMNIK_INNER=1` (`providers.agent_env`) and a temporary directory of its own in `TMPDIR`. Nothing else changes. A CLI that the user signed in with an API key keeps working, because JAMNIK neither adds nor removes credential variables.
- Model usage is billed to the user's own account under the user's own agreement with Anthropic or OpenAI. JAMNIK has no server, account, or payment flow, and it does not relay model traffic.
- JAMNIK's own code opens no network connection. Telemetry is an absence of code, and `tests/test_provider_compliance.py::test_nothing_phones_home` keeps it that way.

## Findings

### Authentication and subscriptions

**P-01. JAMNIK never collects, stores, or forwards provider credentials.**
- Type: Terms.
- Status: Met, enforced.
- Sources, verified 2026-12-21:
  - Claude Code, [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance): "developers may not collect, store, or intermediate Claude.ai credentials or session tokens — sign-in to a Claude account must complete through Anthropic's own flow."
  - Codex, [Authentication](https://developers.openai.com/codex/auth): "treat `~/.codex/auth.json` like a password … Don't commit it, paste it into tickets, or share it."
  - Anthropic [Consumer Terms](https://www.anthropic.com/legal/consumer-terms), effective Oct 8, 2025, and OpenAI [Terms of Use](https://openai.com/policies/row-terms-of-use/) and [EU Terms of Use](https://openai.com/policies/eu-terms-of-use/): you may not share account credentials or make the account available to anyone else.
- Enforcement in `tests/test_provider_compliance.py`:
  - No shipped source (Python, TypeScript, Rust) mentions a credential store, an auth-mode setting, or an endpoint override.
  - The provider credential variable names appear only in `src/jamnik/providers.py`.
  - Each CLI receives the user's environment; only `TMPDIR` differs.

**P-02. JAMNIK offers no claude.ai or ChatGPT login and makes no calls on another person's behalf.**
- Type: Terms.
- Status: Met by design.
- Source: Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), verified 2026-12-21. Anthropic does not permit third-party developers "to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users". The same section says this does not "prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription".
- Why JAMNIK fits: the person who runs JAMNIK is the person signed in to the CLI, on their own machine. JAMNIK never runs as a service for other users.
- Rule: hosting JAMNIK as a service for other users, or sharing one CLI sign-in between users, is out of scope and is not allowed (ADR 0012).

**P-03. The agent CLIs run unmodified, and every authentication method they offer stays available.**
- Type: Terms.
- Status: Met, enforced.
- Source: Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), verified 2026-12-21. "The Claude Code binary must not be modified … customers may not remove, disable, or restrict any authentication method built into it."
- Strictly, this clause governs products that preinstall or run Claude Code. JAMNIK follows it anyway.
- JAMNIK never passes `--bare`. That flag would make `claude -p` ignore the user's subscription sign-in ([Run Claude Code programmatically](https://code.claude.com/docs/en/headless)). JAMNIK also never sets Codex login, auth-store, or base-URL options.
- Enforcement: the argv of every CLI call is checked against the forbidden list in the compliance test.

**P-04. Automated use of a consumer subscription.**
- Type: **Needs interpretation**.
- Status: open question; mitigated.
- The terms point in two directions:
  - Anthropic's [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) (effective Oct 8, 2025) prohibit access "through automated or non-human means, whether through a bot, script, or otherwise", "except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it".
  - Anthropic documents `claude -p` for scripts and CI ([Run Claude Code programmatically](https://code.claude.com/docs/en/headless)). Its compliance page says that "advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK", which reads as a permitted use within limits.
  - OpenAI's Terms of Use prohibit "automatically or programmatically extracting data or Output". OpenAI also documents `codex exec` for scripts ([Non-interactive mode](https://developers.openai.com/codex/non-interactive-mode)), and its auth page says that with a ChatGPT sign-in, "Codex usage follows your ChatGPT workspace" plan.
  - Sources verified 2026-12-21.
- Open question: neither provider says whether a third-party orchestrator that drives the documented headless mode on a consumer plan counts as "explicitly permitted".
- What JAMNIK does to stay within ordinary, individual use:
  - Every run starts from an explicit user action.
  - There are no scheduled or background runs.
  - Each run is bounded (P-07).
  - Nothing retries on its own (P-05).
- Recommendation for heavy or commercial use: sign the CLI in with an API key. Both providers name the API key as the default for programmatic use.
- Action: before any commercial release, get a written answer from Anthropic (the compliance page links to its [sales contact](https://www.anthropic.com/contact-sales)) and from OpenAI.

**P-05. JAMNIK does not circumvent rate or usage limits.**
- Type: Terms.
- Status: Met, enforced.
- Source: OpenAI [EU Terms of Use](https://openai.com/policies/eu-terms-of-use/), updated January 16, 2026, verified 2026-12-21. Prohibited: "circumventing any rate limits or restrictions or bypassing any protective measures or safety mitigations". Anthropic's Consumer Terms describe plan "Technical Limitations".
- What JAMNIK does:
  - A limit error stops the run as `failed`, with `failure.kind = "limit"` (`src/jamnik/failures.py`, which also recognises the `rate_limit` category in Claude Code's output).
  - Nothing calls the agent again on its own; only the user can press Retry.
  - JAMNIK never switches accounts or keys and never spreads calls across accounts.
- Enforcement: `tests/test_runtime.py::test_a_run_stopped_by_the_provider_limit_says_so` asserts exactly one agent call after a limit error.

**P-06. The repository's code never sees the user's provider credentials.**
- Type: Security.
- Status: Partial.
- Source: Codex [Non-interactive mode](https://developers.openai.com/codex/non-interactive-mode), verified 2026-12-21. "Do not set `OPENAI_API_KEY` or `CODEX_API_KEY` as a job-level environment variable in workflows that check out or run repository-controlled code."
- What JAMNIK does: it runs the repository's check commands (tests, linters) without any variable in `providers.CREDENTIAL_ENV`. Those are the Anthropic, Claude Code, OpenAI, and Codex key and token variables (`providers.check_env`, used by `verify.run_command`).
- Enforcement: `test_repository_checks_never_see_provider_credentials`. A mutation check confirmed that the test fails when the filter is removed: 7 variables leaked.
- Also: check commands run only in repositories the user trusted, and only commands that were there at trust time (ADR 0015).
- Residual risk: commands that the agent itself runs inside its session inherit the CLI's environment, because a CLI signed in with an API key needs it. A user who signs in through the CLI's own login flow keeps the credential in the CLI's store, not in the environment, so it never reaches repository code. The Privacy notice recommends that path.

**P-07. Each run is bounded, and only one runs at a time.**
- Type: Terms and Needs interpretation.
- Status: Met, enforced.
- Sources:
  - Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), verified 2026-12-21: limits "assume ordinary, individual usage".
  - `docs/RESOURCE-POLICY.md`: no parallel model calls.
- What JAMNIK does:
  - Every run has `Limits`: at most 2 fix rounds, 2,000,000 tokens, and an optional dollar cap (`src/jamnik/loop.py`). A run that reaches a cap stops as `over_budget`.
  - The Core refuses `runs.start` and `runs.resume` while one of its runs is still working (`runtime.Server._refuse_if_busy`).
  - Model-backed evals refuse to start without `JAMNIK_LLM_BUDGET` and run with one worker (`evals/quota.py`).
  - The Claude Code hook makes no model call unless the prompt starts with `jj `.
- Enforcement: `tests/test_runtime.py::test_only_one_agent_run_works_at_a_time`, and `tests/test_bench.py` for the eval gate.
- Residual risk: the one-run rule holds within one Core process. A `jamnik run` started in a terminal at the same time is not counted.

### Codex CLI, Codex App Server, Claude Code, and MCP

**P-08. Codex sign-in for automation.**
- Type: Terms (official documentation) and Security.
- Status: Met by design.
- Sources, verified 2026-12-21:
  - Codex [Authentication](https://developers.openai.com/codex/auth): "Use API key authentication for programmatic Codex CLI workflows, such as CI/CD jobs."
  - Codex [Maintain Codex account auth in CI/CD](https://developers.openai.com/codex/auth/ci-cd-auth): ChatGPT-managed auth is "an advanced workflow for enterprise and other trusted private" runners. "Do not use this workflow for public or open-source repositories."
- What JAMNIK does: it runs on the user's own Mac with the user's own sign-in. It never copies `auth.json` anywhere, and it ships no CI integration.
- Rule: if JAMNIK is ever run in CI, the documentation must say to use an API key, never a copied ChatGPT sign-in (ADR 0012).

**P-09. Codex App Server.**
- Type: Terms (official documentation) and Security.
- Status: **Limited use** since 2026-12-22 ([ADR 0025](adr/0025-model-choice-and-call-ledger.md)): JAMNIK reads `model/list` and `account/rateLimits/read` over stdio, in the user's own signed-in Codex. It starts no thread, makes no model call, and signs nobody in through it. Whether a third-party client may read these is one of the open questions to OpenAI (`docs/legal/PROVIDER-QUESTIONS.md`, question 5).
- Source: [Codex App Server](https://developers.openai.com/codex/app-server), verified 2026-12-21. The App Server "is the interface Codex uses to power rich clients". It offers managed login modes (`apiKey`, `chatgpt`, `chatgptDeviceCode`). It also offers an experimental `chatgptAuthTokens` mode, "intended for host apps that already own the user's ChatGPT auth lifecycle", in which the host supplies and refreshes the tokens itself.
- Rule for adoption (ADR 0012): JAMNIK may use only the managed login modes, in which Codex runs the sign-in. It never uses `chatgptAuthTokens`, because that would make JAMNIK hold ChatGPT tokens (P-01).
- Enforcement: `providers.ask_app_server` refuses every method except the two reads, and the compliance test forbids the string `chatgptAuthTokens` in shipped code. Account and credit identifiers in the reply are dropped on read.
- New wording, read 2026-12-22 (section "Auth endpoints", <https://learn.chatgpt.com/docs/app-server>): "If you've built a local or open-source application using Codex app-server authentication, you can continue using it, though we recommend migrating to Sign in with ChatGPT so users have greater control over and visibility into their usage." and "App-server authentication has never been permitted for commercial or hosted services." JAMNIK does not use App Server authentication: Codex is already signed in. The two reads do rely on that sign-in, so how the sentence applies to them is unclear, and it matters before any paid offering. Agent turns stay on `codex exec` ([ADR 0035](adr/0035-one-conversation-from-question-to-change.md)).
- Note: the App Server documentation itself points automation and CI at the Codex SDK. Codex CLI 0.177.4 and 0.179.0 label `codex app-server` experimental in their help (checked 2026-12-21 and 2026-12-22). ADR 0016 records when and how JAMNIK would run agents through it.

**P-10. Claude Agent SDK.**
- Type: Terms.
- Status: **Not applicable**: JAMNIK does not use the Agent SDK.
- Source: [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview), verified 2026-12-21: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK. Use the API key authentication methods … instead."
- Rule for adoption (ADR 0012): a JAMNIK backend built on the Agent SDK uses API key authentication only, unless Anthropic approves otherwise in writing.

**P-11. Limits on what the agent can do on its own.**
- Type: Security, based on provider documentation.
- Status: Met, enforced.
- Sources, verified 2026-12-21:
  - Codex [Non-interactive mode](https://developers.openai.com/codex/non-interactive-mode): "Use `danger-full-access` only in a controlled environment."
  - Codex [Sandbox](https://developers.openai.com/codex/concepts/sandboxing): `workspace-write` lets the agent "edit within the workspace, and run routine local commands inside that boundary".
- What JAMNIK does:
  - Every agent works in its own git worktree under `$JAMNIK_HOME/worktrees`. The user's checkout changes only when the user chooses Take.
  - Codex runs with `--sandbox workspace-write` and `approval_policy="never"`.
  - Claude Code runs with `--permission-mode acceptEdits`. Its tools are limited to Read, Edit, Write, Glob, Grep, and `Bash(<check command>:*)` for the repository's own check commands.
  - Neither CLI loads the user's own MCP servers, skills, or Codex config unless the user turns on `user_tools`.
- Enforcement: the compliance test forbids `danger-full-access`, `--dangerously-*`, `bypassPermissions`, and `--yolo` in shipped code. At run time, `providers.launch` refuses to start a CLI with any `--dangerously-*` flag, an unsafe sandbox or permission mode, `--trust`, `--profile`, settings overrides, or a `-c` key outside an allow-list (`tests/test_trust.py`).

**P-12. Hooks defined in the repository run during Claude Code runs.**
- Type: Security.
- Status: Mitigated by workspace trust (2026-12-21); residual risk remains.
- Source: [Run Claude Code programmatically](https://code.claude.com/docs/en/headless), verified 2026-12-21: "If you omit `--bare`, `claude -p` runs the hooks in a project's `.claude/settings.json` and connects the MCP servers in its `.mcp.json`, even in a folder you've never trusted."
- What JAMNIK does:
  - It passes `--strict-mcp-config`, so the repository's `.mcp.json` servers do not connect.
  - Hooks still run. `--bare` would stop them, but it would also drop the user's subscription sign-in (P-03).
- Mitigation: workspace trust (ADR 0015). JAMNIK starts no agent in a repository the user has not trusted after seeing its hooks listed. A change to anything under `.claude/` or `.codex/` or to `.mcp.json` requires trust again, and an agent that writes there in its worktree fails its run before the next turn. Claude Code agents also get deny rules for edits to those paths.
- Codex hooks (`.codex/hooks.json`) load only for projects Codex trusts, after the user reviews each hook ([Codex hooks](https://developers.openai.com/codex/hooks), verified 2026-12-21). JAMNIK never passes `--trust` or `--dangerously-bypass-hook-trust`.
- Residual risk: a trusted hook runs with the user's permissions.
- Watch item: the same page says `--bare` "will become the default for `-p` in a future release". That change would stop subscription sign-in for JAMNIK's Claude runs. ADR 0012 records the response: keep it opt-in if Claude Code allows it, or document API key sign-in.

**P-13. JAMNIK's own MCP server.**
- Type: Security, based on the MCP specification.
- Status: Met by design.
- Source: MCP [Security Best Practices](https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices), verified 2026-12-21. "Token passthrough is explicitly forbidden". The same page recommends the stdio transport to limit access to the MCP client.
- What JAMNIK does: `jamnik mcp` serves over stdio only (`src/jamnik/mcp_server.py`). It has no HTTP listener and no OAuth, and it accepts or forwards no tokens. Memory claims that look like credentials are refused (`memory.SECRET_VALUE`).

### Distribution and commercial use

**P-14. Commercial use of the integrations.**
- Type: Terms and Needs interpretation.
- Status: Open; needed before any paid offering.
- Source: Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), verified 2026-12-21. "Preinstalling or running Claude Code in your products or services (e.g. in hosted sandboxes or other agent infrastructure) requires agreeing to our Commercial Terms of Service." The same page says "Customers may not pay for, resell, or intermediate Claude usage on their end users' behalf."
- Today JAMNIK is free MIT software that the user runs locally against a CLI the user installed. Whether a paid JAMNIK, such as a paid app or a support subscription, counts as "running Claude Code in your products" needs interpretation.
- Rules for any commercial version (ADR 0012):
  - Never bundle or preinstall `claude` or `codex`.
  - Never bill for, pool, or relay model usage.
  - Each end user signs in with their own account or key.
  - Accept Anthropic's Commercial Terms and OpenAI's [Services Agreement](https://openai.com/policies/services-agreement/) if counsel finds they apply.

**P-15. No resale or pooling of model access.**
- Type: Terms.
- Status: Met by design.
- Sources: Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance). Anthropic [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) prohibit using the services to "resell the Services". OpenAI Terms of Use prohibit making an account "available to anyone else". All verified 2026-12-21.
- What JAMNIK does: it has no server, account system, or billing. Usage is billed to the person signed in to the CLI.

**P-16. Trademarks of Anthropic and OpenAI.**
- Type: Terms.
- Status: Met, after this audit.
- Sources, verified 2026-12-21:
  - Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance): you may say "in plain text" that a product runs Claude Code, but you may not use the names or logos in your own product name or logo, or suggest endorsement.
  - Anthropic [Trademark Guidelines](https://www.anthropic.com/legal/trademark-guidelines), effective Aug 1, 2024: no implied affiliation, and "do not use a trademark symbol".
  - OpenAI [brand guidelines](https://openai.com/brand/): keep references "factual and separate from your branding", "make clear to users that your product is independently developed and is not affiliated with, endorsed by or sponsored by OpenAI", and do not use OpenAI model names or "GPT" in product names.
- What JAMNIK does:
  - It uses the names "Claude Code" and "Codex" in plain text only. It shows no provider logos and uses no ™ marks.
  - The desktop Welcome screen and the README now say that JAMNIK is independent and not affiliated with or endorsed by Anthropic or OpenAI.
  - The UI shows a model id only when the user selects one.

**P-17. Who owns model output, and copyright in AI-assisted code.**
- Type: **Needs interpretation**.
- Sources, verified 2026-12-21:
  - OpenAI EU Terms of Use: "you … own the Output. We hereby assign to you all our right, title, and interest, if any, in and to Output."
  - Anthropic Consumer Terms: "we assign to you all our right, title, and interest (if any) in Outputs".
  - Anthropic Commercial Terms: the customer "owns its Outputs".
- These clauses transfer whatever rights the provider has. They do not decide whether AI-generated code is protected by copyright at all. That depends on the jurisdiction and on how much human authorship the code has.
- JAMNIK's repository contains code written with AI assistance (commits carry `Co-Authored-By: Claude`). It is published under MIT by its human author.
- Action: before commercial use, get legal advice on how far copyright protects AI-assisted parts of the code, and on the MIT grant for them.

**P-18. Non-compete and "competing model" clauses.**
- Type: **Needs interpretation**; low risk.
- Sources: OpenAI Terms of Use prohibit "using Output to develop models that compete with OpenAI". Anthropic Consumer Terms prohibit using the services "to develop any products or services that compete with our Services, including to develop or train any artificial intelligence or machine learning algorithms or models". Both verified 2026-12-21.
- What JAMNIK does: it trains no models. Its benchmarks (`evals/`) measure JAMNIK's specs, not a model. JAMNIK orchestrates the providers' own coding agents and does not replace them, but "compete with our Services" is broad.
- Action: include this clause in the legal review in P-14.

**P-19. Licenses of all dependencies.**
- Type: Law (copyright, through each license).
- Status: Met, enforced.
- Survey on 2026-12-21:
  - The Core ships 35 Python runtime packages on macOS, all permissive: MIT, BSD, Apache-2.0, ISC, PSF-2.0, and MIT-0. Three more (`colorama`, `pywin32`, `httpx2-jsfetch`) install only on other platforms and were not checked here.
  - The desktop bundle compiles in 232 Rust crates and 31 npm packages. Their licenses are MIT, Apache-2.0, BSD, ISC, Zlib, Unicode-3.0, Unlicense, CC0, 0BSD, and five MPL-2.0 crates: `cssparser`, `cssparser-macros`, `selectors`, `dtoa-short`, and `option-ext`.
  - The Mona Sans and Martian Mono fonts are under OFL-1.1, and their licenses ship with them (`desktop/src/fonts/OFL-*.txt`).
  - No GPL, LGPL, AGPL, SSPL, or other source-available license appears.
- Enforcement (ADR 0013):
  - `scripts/third_party.py` fails on any license outside the allow list. CI runs it for the Core and for the desktop app.
  - It writes `desktop/THIRD-PARTY-NOTICES.md`, the license texts of everything compiled into the app, and the app bundle includes that file and `LICENSE`. CI fails when the notices are stale.
  - `tests/test_third_party.py` covers how the gate reads license expressions.
- Residual gap: 16 crates publish no license file. For them, the notices list the license expression from the crate's metadata, because no copyright line exists to copy.

**P-20. MPL-2.0 crates in the desktop bundle.**
- Type: Law (license).
- Status: Met.
- The MPL-2.0 crates are used unmodified. Their source is on crates.io at the exact versions in `Cargo.lock`, and the notices file lists them with the MPL text. A modified MPL file would have to be published under MPL-2.0.

**P-21. Clearance for the name "JAMNIK".**
- Type: **Needs interpretation**.
- Status: Open.
- "Jamnik" is the common Polish word for dachshund.
- Preliminary check on 2026-12-21 ([legal/NAME-AVAILABILITY.md](legal/NAME-AVAILABILITY.md)): the name is free on PyPI, npm, crates.io, and Homebrew, and no software product named Jamnik was found. The trademark registers could not be searched automatically, so nothing is known about registered marks.
- Action: before commercial use, search the EUIPO, USPTO, WIPO, and Polish UPRP registers by hand or through an attorney, and decide whether to register the name.

### Privacy, the AI Act, and the Cyber Resilience Act

**P-22. GDPR.**
- Type: Law and Needs interpretation.
- Status: Met by design for the project.
- Source: Regulation (EU) 2016/679 ([EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj)), Art. 2(2)(c) and Art. 4(7).
- The maintainer receives no personal data from JAMNIK: there is no telemetry, no account, and no server.
- When a user or organization runs JAMNIK, prompts and repository content go to Anthropic or OpenAI through the CLI, under the user's own account and agreement. The user, or their employer, decides what is sent. When that content includes personal data, the user or employer is likely the controller and needs a legal basis and, for business use, a data processing agreement with the provider. The household exemption covers only purely personal activity.
- Who is the controller in a given deployment needs interpretation.
- What JAMNIK stores and how to delete it is in [PRIVACY.md](PRIVACY.md).

**P-23. EU AI Act.**
- Type: Law and **Needs interpretation**.
- **Update 2026-12-21:** re-checked against the Official Journal texts and the Commission's guidelines in [legal/EU-REGULATORY-REVIEW.md](legal/EU-REGULATORY-REVIEW.md). The Digital Omnibus is verified (Regulation (EU) 2026/1744, OJ L 24.7.2026; the 2 December 2026 transition is Art. 111(4)). The Article 50 guidelines, C(2026) 7702, exclude source code from Art. 50(2) (para. 68). Still open: whether JAMNIK is an AI system when it orchestrates an agent, and who provides the natural-language spec and report text. The text below is the original finding.
- Sources:
  - Regulation (EU) 2024/1689 ([EUR-Lex](https://eur-lex.europa.eu/eli/reg/2024/1689/oj)), Art. 2(12) and Art. 50. EUR-Lex refused automated access during this audit, so the text was read on the [AI Act Explorer](https://artificialintelligenceact.eu/article/50/), verified 2026-12-21.
  - The Digital Omnibus amendment (reported as Regulation (EU) 2026/1744): read only in secondary sources, **not verified against the Official Journal**.
- Art. 2(12) excludes AI systems "released under free and open-source licences" unless they are high-risk, fall under Art. 5, or fall under Art. 50.
- A coding assistant is not an Annex III high-risk use, and no Art. 5 practice applies.
- Art. 50(2) requires providers of AI systems "generating synthetic … text content" to mark outputs in a machine-readable way. The obligation applies from 2 August 2026, and secondary sources report a transition until 2 December 2026 for systems already on the market. It does not apply to systems that "perform an assistive function for standard editing".
- The open question has three parts:
  - Is JAMNIK a "provider" of that output, or does the model provider generate it?
  - Is source code synthetic "text content"?
  - Does the editing exception apply?
- What JAMNIK already does: each run's changes are kept on a separate `jamnik/` branch in their own worktree, with a stored spec and evidence. That records provenance but is not a formal Art. 50 marking.
- Action: get legal advice before any commercial release. If marking is required, add a machine-readable provenance trailer to delivered changes.

**P-24. EU Cyber Resilience Act.**
- Type: Law.
- **Update 2026-12-21:** re-checked against Regulation (EU) 2024/2847 (recital 18, Art. 3(14), 3(22), 3(48), Art. 71) and the Commission guidance C/2026/6013, section 3.2, in [legal/EU-REGULATORY-REVIEW.md](legal/EU-REGULATORY-REVIEW.md). Paid support or donations alone are unlikely to bring a free JAMNIK into scope (guidance para. 55 to 61); a paid version, or paid access or maintenance, would.
- Status: Not applicable today; plan for commercial use.
- Source: Regulation (EU) 2024/2847. The European Commission's [CRA open source page](https://digital-strategy.ec.europa.eu/en/policies/cra-open-source) (last updated 30 Nov 2026) and [CRA overview](https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act) were verified 2026-12-21.
- Free and open-source software "that are not monetised by their manufacturers should not be considered to be a commercial activity" and falls outside the CRA. The steward regime applies to "legal persons" that support FOSS intended for commercial activities. JAMNIK is not monetised and is maintained by a natural person.
- If JAMNIK is monetised, it becomes a product with digital elements, and the full manufacturer obligations apply. Reporting obligations have applied since 11 September 2026; the main obligations apply from 11 December 2027.
- Already in place: [SECURITY.md](../SECURITY.md) with a private reporting channel, a supported-versions policy, and a third-party inventory (`THIRD-PARTY-NOTICES.md`).
- Missing for a commercial version: a machine-readable SBOM, a conformity assessment, a support period, and a process for reporting vulnerabilities within 24 hours.

### Data security

**P-25. Local data at rest.**
- Type: Security.
- Status: Met, enforced.
- Storage:
  - Requests, specs, evidence, run state, and memory live in SQLite at `$JAMNIK_HOME/jamnik.db`, which defaults to `~/.local/state/jamnik`.
  - Traces, logs, and worktrees live under the same directory.
- Permissions: the directory is `0700` and the database is `0600`. Both are tightened again on every open, so older stores are fixed too (`store.connect`).
- Enforcement: `test_local_history_is_readable_only_by_the_user`.
- Secret files (`.env`, keys, credentials files) are excluded from repository scans, diffs, and change hashes (`repo.SECRET`).
- Agent worktrees contain only tracked files, so git-ignored secrets are not copied into them.
- The database is not encrypted. It relies on macOS user isolation and FileVault.

**P-26. What the providers keep.**
- Type: Terms; for the user's information.
- Status: documented.
- Prompts and code that the agent reads are processed and kept under the provider's policy for the user's account. For Claude Code, see [Data usage](https://code.claude.com/docs/en/data-usage), verified 2026-12-21: consumer accounts may be used for training when the setting is on, and commercial accounts are not trained on by default. JAMNIK cannot change these settings. [PRIVACY.md](PRIVACY.md) points users to them.

## Open actions

| ID | Action | Owner | Needed before |
| --- | --- | --- | --- |
| P-04, P-14, P-18 | Send the drafted questions ([legal/PROVIDER-QUESTIONS.md](legal/PROVIDER-QUESTIONS.md)) and get written confirmation from Anthropic and OpenAI that a third-party local orchestrator may drive `claude -p` and `codex exec` on consumer plans, and what a paid JAMNIK would need | Maintainer, with counsel | Any paid offering |
| P-17 | Legal opinion on copyright in AI-assisted code under the MIT grant | Counsel | Commercial use |
| P-21 | Trademark register search for "JAMNIK" (preliminary check done; registers not searched) | Maintainer or attorney | Commercial use |
| P-23 | Art. 50 and AI system questions left open in the regulatory review (Omnibus text verified) | Counsel | Commercial use |
| P-24 | SBOM at release, support period, CRA reporting process | Maintainer | Monetisation |
| P-12 | Re-check `--bare` defaults on every Claude Code upgrade | Maintainer | Each release |
| All | Re-verify every source in this file | Maintainer | Each release |

## Sources checked on 2026-12-21

Anthropic:
- [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
- [Claude Code authentication](https://code.claude.com/docs/en/authentication)
- [Run Claude Code programmatically](https://code.claude.com/docs/en/headless)
- [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview)
- [Claude Code data usage](https://code.claude.com/docs/en/data-usage)
- [Consumer Terms](https://www.anthropic.com/legal/consumer-terms), effective Oct 8, 2025
- [Commercial Terms](https://www.anthropic.com/legal/commercial-terms)
- [Usage Policy](https://www.anthropic.com/legal/aup)
- [Trademark Guidelines](https://www.anthropic.com/legal/trademark-guidelines), effective Aug 1, 2024

OpenAI:
- [Terms of Use](https://openai.com/policies/row-terms-of-use/)
- [EU Terms of Use](https://openai.com/policies/eu-terms-of-use/), updated January 16, 2026
- [Usage policies](https://openai.com/policies/usage-policies/)
- [Services Agreement](https://openai.com/policies/services-agreement/)
- [Brand guidelines](https://openai.com/brand/)
- Codex: [authentication](https://developers.openai.com/codex/auth), [CI/CD auth](https://developers.openai.com/codex/auth/ci-cd-auth), [non-interactive mode](https://developers.openai.com/codex/non-interactive-mode), [sandbox](https://developers.openai.com/codex/concepts/sandboxing), [App Server](https://developers.openai.com/codex/app-server)
- [Codex CLI license (Apache-2.0)](https://github.com/openai/codex/blob/main/LICENSE)

MCP:
- [Security Best Practices, 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices)

EU:
- GDPR, [Regulation (EU) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj)
- AI Act, [Regulation (EU) 2024/1689](https://eur-lex.europa.eu/eli/reg/2024/1689/oj), read through the AI Act Explorer for [Art. 2](https://artificialintelligenceact.eu/article/2/) and [Art. 50](https://artificialintelligenceact.eu/article/50/)
- Cyber Resilience Act, [Regulation (EU) 2024/2847](https://eur-lex.europa.eu/eli/reg/2024/2847/oj), through the Commission's [open source](https://digital-strategy.ec.europa.eu/en/policies/cra-open-source) and [overview](https://digital-strategy.ec.europa.eu/en/policies/cyber-resilience-act) pages
