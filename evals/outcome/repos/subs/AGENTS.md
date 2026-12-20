# subs

Subscription billing. TypeScript on Node 24 (types are stripped at runtime, no build step, no dependencies).

- Run tests with `npm test`. Import local files with the `.ts` extension.
- Business rules: `docs/billing.md`.
- `src/index.ts` is the public API used by the mobile app. Never remove or rename an export; add a new one and keep the old one working.
- Money is integer cents.
