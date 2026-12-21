# 0014. Local data, no telemetry, and the regulatory position

Status: accepted, 2026-12-21

## Context

JAMNIK stores the user's requests, specs, agent messages, and check output, and it starts agents that send repository content to model providers. Three EU regulations may apply: the GDPR, the AI Act, and the Cyber Resilience Act. How they apply depends on facts the design controls: whether the maintainer receives data, whether the software is monetised, and how the product is used. `docs/PROVIDER-COMPLIANCE.md` (P-22 to P-26) holds the analysis and the open questions. `docs/PRIVACY.md` is the notice for users.

## Decision

1. **No telemetry, no server.** JAMNIK's own code opens no network connection. Crash reports, usage analytics, and update checks that send data are not added without a new decision, and they would have to be opt-in. `test_nothing_phones_home` enforces this for the Python, TypeScript, and Rust sources and for the Rust dependency manifest.
2. **Local data is private to the user.** The store directory is `0700` and the database is `0600`, reapplied on every open. Secret files stay out of scans, diffs, and hashes. Memory refuses values that look like credentials.
3. **Deletion is simple.** Everything JAMNIK keeps lives under one directory, `$JAMNIK_HOME`. The privacy notice says what each part holds and how to remove it.
4. **Regulatory position, stated with its limits.**
   - GDPR: the maintainer is not a controller of users' data, because none is received. The user, or the user's organization, decides what the agent sends to a provider.
   - AI Act: JAMNIK is released under a free and open-source licence (Art. 2(12)) and is not high-risk. Whether Art. 50(2) marking applies is open.
   - Cyber Resilience Act: free and open-source software that is not monetised is out of scope.
   - These positions hold only while JAMNIK stays free, local, and unmonetised. None of them is a claim of legal compliance.
5. **Changing the business model means re-assessing first.** Monetising JAMNIK, hosting it, or adding any data flow to the maintainer reopens this decision and the open actions in `docs/PROVIDER-COMPLIANCE.md` before release.

## Consequences

- The store is not encrypted. JAMNIK relies on macOS account isolation and FileVault, and the privacy notice says so.
- Without telemetry, crashes and usage are unknown unless users report them. That is accepted.
- A commercial version takes on Cyber Resilience Act manufacturer duties: an SBOM, a support period, and vulnerability reporting. It also needs legal answers on AI Act Art. 50 and the provider terms. Those are planned work, not hidden assumptions.
