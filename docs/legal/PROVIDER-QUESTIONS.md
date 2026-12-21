# Questions for Anthropic and OpenAI

Status: draft, 2026-12-21. Not sent. The maintainer decides whether, when, and through which channel to send them. Answers, when they arrive, go into [PROVIDER-COMPLIANCE.md](../PROVIDER-COMPLIANCE.md) with their date, and ADR 0012 or 0016 changes if an answer requires it.

Each question can be answered with yes, no, or a condition. Each cites the passage that raises it. The questions describe JAMNIK the same way for both providers, so the answers can be compared.

## Description of JAMNIK to include

> JAMNIK is an open-source (MIT) desktop app and command-line tool, maintained by an individual developer and distributed free of charge. It runs on the user's own computer. When the user starts a task, JAMNIK compiles the request into a specification and, if the user chooses, runs the coding agent the user installed and signed in to (`claude -p` or `codex exec`) in a separate git worktree, then runs the repository's own tests to check the result.
>
> JAMNIK does not bundle, modify, or download the agent CLIs. It does not read, store, or forward credentials, and it offers no sign-in of its own; sign-in happens only in the CLI's own flow. It has no server, no user accounts, no telemetry, and no billing. Each run starts from an explicit user action, runs one agent at a time, is bounded in rounds and tokens, and never retries on its own after a usage limit. Source: https://github.com/michalkonwiak/jamnik. Our reading of your terms, with sources: docs/PROVIDER-COMPLIANCE.md in that repository.

## For Anthropic

Channel: the Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) page directs commercial questions to [sales](https://www.anthropic.com/contact-sales).

### Current open-source model

1. **Consumer plans.** Your Consumer Terms prohibit access "through automated or non-human means … except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it". Your documentation describes `claude -p` for programmatic use. May a user on a Pro, Max, or Ultra plan let a third-party local tool such as JAMNIK start `claude -p` on their behalf, on their own machine, when each run starts from their explicit action? If yes, are there conditions (volume, frequency, interactive presence of the user)?
2. **"Route requests … on behalf of their users".** Your compliance page says third-party developers may not "route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users". Does that clause cover a local tool that starts the user's own, unmodified Claude Code binary, signed in by the user, without seeing the credentials? We read it as not covering that case; please confirm or correct.
3. **Flags.** JAMNIK passes `--permission-mode acceptEdits`, `--allowedTools`, `--disallowedTools`, `--strict-mcp-config`, `--disable-slash-commands`, `--output-format json`, `--resume`, and `--model`. It never passes `--bare`, `--settings`, or `--dangerously-skip-permissions`. Is any of the flags we pass a problem for use with a consumer subscription?
4. **`--bare` becoming the default.** Your headless documentation says `--bare` "will become the default for `-p` in a future release". Will subscription sign-in remain available to `claude -p` without `--bare` after that change? If not, is API key sign-in the only supported path for tools like JAMNIK?
5. **Naming.** May JAMNIK describe itself in plain text as "works with Claude Code", with a statement that it is independent and not affiliated with or endorsed by Anthropic, and no logos or trademark symbols?

### Possible commercial model

None of these models is planned. We ask so that any future decision starts from your answer.

6. **Paid app, user's own sign-in.** If JAMNIK were sold as a paid desktop app (or with paid features) while every user still installs Claude Code and signs in with their own account, would that count as "preinstalling or running Claude Code in your products or services", which "requires agreeing to our Commercial Terms of Service"?
7. **Consumer plans in a paid product.** In that case, may users keep using their own Pro, Max, or Ultra subscription, or must a paid third-party tool require API key or Claude for Work sign-in?
8. **Paid support only.** Does the answer change if the software stays free and only support or consulting is paid?
9. **Agent SDK.** Your Agent SDK documentation says that, "unless previously approved", third-party developers may not offer claude.ai login or rate limits for their products. If JAMNIK added an Agent SDK backend that uses only the user's own API key, is any approval needed? How would a developer apply for the approval mentioned?
10. **Competition clause.** Your Consumer Terms prohibit using the services "to develop any products or services that compete with our Services". Does a tool that orchestrates Claude Code, and does not train models, fall under this clause?

## For OpenAI

Channel: OpenAI's support or sales contact for Codex. The Codex documentation names no specific channel for third-party integrations; confirming the right channel is the first step.

### Current open-source model

1. **ChatGPT plans.** Your Terms of Use prohibit "automatically or programmatically extracting data or Output". Your documentation describes `codex exec` for scripts and says that with a ChatGPT sign-in, "Codex usage follows your ChatGPT workspace" plan. May a user signed in with ChatGPT let a third-party local tool start `codex exec` on their own machine, when each run starts from their explicit action? Any conditions?
2. **Integration path.** Your App Server documentation calls it "the interface Codex uses to power rich clients", while your CLI marks `codex app-server` as experimental and the documentation points automation at the Codex SDK. For a local open-source desktop client, which interface does OpenAI recommend today: `codex exec`, the App Server, or the Codex SDK? Is the App Server supported for third-party clients?
3. **Login modes.** JAMNIK would use only the App Server's managed login modes (`apiKey`, `chatgpt`, `chatgptDeviceCode`), with sign-in completed by Codex, and never `chatgptAuthTokens`. Is a third-party client allowed to start the `chatgpt` or `chatgptDeviceCode` login flow for the user, or should it send the user to `codex login`?
4. **Flags and config.** JAMNIK passes `--sandbox workspace-write`, `-c approval_policy="never"`, `--ignore-user-config`, `--json`, and `--model`, and it never passes `--dangerously-bypass-approvals-and-sandbox`, `--trust`, or `--dangerously-bypass-hook-trust`. Is any of the flags we pass a problem with a ChatGPT sign-in?
5. **Account status.** May a third-party client call `codex login status`, or the App Server's `account/read` and `account/rateLimits/read`, to show the user whether they are signed in and how close they are to a limit?
6. **Naming.** Your brand guidelines ask for references to be "factual and separate from your branding". May JAMNIK say in plain text that it "works with the Codex CLI", with an independence statement and no logos?

### Possible commercial model

7. **Paid app, user's own sign-in.** If JAMNIK were sold while each user signs in to their own Codex CLI, which terms apply: the Terms of Use, the Services Agreement, or a separate agreement?
8. **ChatGPT sign-in in a paid product.** May users of a paid third-party tool use their ChatGPT plan, or must the tool require an API key?
9. **Paid support only.** Does the answer change if the software stays free and only support is paid?
10. **Competition clause.** Your Terms of Use prohibit "using Output to develop models that compete with OpenAI". JAMNIK trains no models. Please confirm that orchestrating Codex is not covered.

## What JAMNIK does until there are answers

- It keeps the design within what the published terms clearly allow (ADR 0012), and recommends API key sign-in for heavy or commercial use.
- It makes no claim of approval or partnership.
- It plans no paid offering before both providers answer questions 6 to 10 (Anthropic) and 7 to 10 (OpenAI) in writing.
