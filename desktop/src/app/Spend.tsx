import type { RunView } from "../core/protocol";
import { formatTokens } from "../core/runs";
import { formatCost, nearBudget, spendParts } from "../core/usage";
import { Fold } from "../ui/kit";

/** Where a run's tokens went. The parts add up to the total, and the total is kept apart from
 * the size of the context, from the run's own budget, and from what a plan allows. */
export function Spend({ run }: { run: RunView }) {
  const spend = run.spend;
  const live = run.status === "running" ? run.live : null;
  const processed = (spend?.processed ?? 0) + (live?.tokens ?? 0);
  if (!processed)
    return (
      <p className="text-[12.5px] leading-relaxed text-faint">
        {!run.agent
          ? "Checks run on this Mac. No model was called and no tokens were used."
          : run.status === "running"
            ? "Token use appears as soon as the agent CLI reports it."
            : "The agent CLI reported no tokens."}
      </p>
    );
  const parts = spend && !live ? spendParts(spend) : [];
  const requests = live ? live.requests || null : (spend?.requests ?? null);
  const context = live ? live.context || null : (spend?.peak_context ?? null);
  const budget = run.limits.max_tokens;
  const spent = run.tokens - run.budgeted_tokens + (live?.tokens ?? 0);
  return (
    <section aria-label="Usage" className="flex flex-col gap-6">
      <div>
        <div className="display text-[30px]">{formatTokens(processed)}</div>
        <div className="text-[12px] text-faint">
          tokens processed{requests ? ` in ${requests} model call${requests === 1 ? "" : "s"}` : ""}
        </div>
        {parts.length > 0 && (
          <>
            <div aria-hidden className="mt-3 flex h-2 gap-[2px]">
              {parts.map((p) => (
                <span key={p.label} style={{ flexGrow: p.tokens, minWidth: 2, background: p.color }} />
              ))}
            </div>
            <dl className="mt-3 flex flex-col gap-2 text-[12.5px]">
              {parts.map((p) => (
                <div key={p.label} className="flex items-baseline gap-2">
                  <span aria-hidden className="size-2 shrink-0" style={{ background: p.color }} />
                  <dt>
                    {p.label}
                    {p.note && <span className="block text-[12px] text-faint">{p.note}</span>}
                  </dt>
                  <dd className="ml-auto">{formatTokens(p.tokens)}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
        <dl className="mt-3 flex flex-col gap-2 border-t border-line pt-3 text-[12.5px]">
          <Row label="Largest context" value={context === null ? "not reported" : formatTokens(context)} />
          <Row
            label="Cost at API prices"
            value={spend?.cost_usd == null ? "not reported" : `≈ ${formatCost(spend.cost_usd)}`}
          />
        </dl>
        {spend?.cost_usd != null && (
          <p className="mt-1.5 text-[12px] leading-relaxed text-faint">
            The CLI's own estimate. A subscription does not bill it.
          </p>
        )}
      </div>
      {spend && spend.causes.length > 0 && !live && (
        <Fold title="Why this much">
          <ul className="flex flex-col gap-2.5 text-[12.5px] leading-relaxed text-muted">
            {spend.causes.map((cause) => (
              <li key={cause}>{cause}</li>
            ))}
          </ul>
        </Fold>
      )}
      <div>
        <div className="flex justify-between gap-3 text-[12.5px]">
          <span>Run budget</span>
          <span>
            {formatTokens(spent)} of {formatTokens(budget)}
          </span>
        </div>
        <div aria-hidden className="mt-2 h-1 bg-ink/10">
          <div
            className={`h-full origin-left transition-[scale] duration-500 ease-(--out) ${nearBudget(spent, budget) ? "bg-refuted" : "bg-ink"}`}
            style={{ scale: `${Math.min(1, Math.max(spent / budget, 0.01))} 1` }}
          />
        </div>
        {nearBudget(spent, budget) && run.status === "running" && (
          <p role="status" className="mt-2 text-[12px] font-medium text-refuted">
            Close to the budget. JAMNIK starts no more work once it is spent.
          </p>
        )}
        <p className="mt-2 text-[12px] leading-relaxed text-faint">
          JAMNIK's own stop for this run. It is not your plan's limit; Usage shows that.
        </p>
      </div>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
