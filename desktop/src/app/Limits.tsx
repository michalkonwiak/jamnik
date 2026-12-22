import { useState } from "react";
import { notes, parseCost, parseTokens, proposal, tokensText } from "../core/limits";
import type { Budget, CapsInput } from "../core/protocol";
import { Callout, Fold } from "../ui/kit";

/** One limit, typed as people write it: 800k, 1.2M, $2. Empty means none, or JAMNIK's figure. */
export function Amount({
  label,
  value,
  placeholder,
  cost,
  onChange,
  least,
}: {
  label: string;
  value: number | null;
  placeholder: string;
  cost?: boolean;
  onChange: (v: number | null) => void;
  least?: number;
}) {
  const shown = value === null ? "" : cost ? String(value) : tokensText(value);
  const [typed, setTyped] = useState<string | null>(null);
  const text = typed ?? shown;
  const read = (t: string) => {
    const n = cost ? parseCost(t) : parseTokens(t);
    return n !== undefined && least && n < least ? undefined : n;
  };
  const wrong = text.trim() !== "" && read(text) === undefined;
  const settle = () => {
    if (typed === null || wrong) return;
    const next = read(typed) ?? null;
    if (next !== value) onChange(next);
    setTyped(null);
  };
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[12px] text-faint">{label}</span>
      <input
        className="field h-9 !text-[13px]"
        value={text}
        placeholder={placeholder}
        aria-invalid={wrong || undefined}
        onChange={(e) => setTyped(e.target.value)}
        // Not while typing: "8" on the way to "800k" is not a limit anyone wants.
        onBlur={settle}
        onKeyDown={(e) => e.key === "Enter" && settle()}
      />
      {wrong && (
        <span role="status" className="text-[12px] text-refuted">
          {cost
            ? "A cost in dollars, such as 2.50."
            : `A number of tokens, such as 800k or 1.2M${least ? `, from ${tokensText(least)}` : ""}.`}
        </span>
      )}
    </label>
  );
}

export const LEAST_CONTEXT = 20_000;

/** The limits of one run: JAMNIK's proposal with its reasons, and what the user sets instead. */
export function RunLimits({
  budget,
  value,
  onChange,
}: {
  budget: Budget | undefined;
  value: CapsInput;
  onChange: (v: CapsInput) => void;
}) {
  const usd = budget?.holds.find((h) => h.limit === "usd");
  const applied: CapsInput = {
    max_usd: value.max_usd ?? budget?.usd,
    max_context: value.max_context ?? budget?.context,
  };
  return (
    <div className="flex flex-col gap-3">
      <Amount
        label="Run budget, in tokens processed"
        value={value.max_tokens ?? null}
        placeholder={budget ? proposal(budget) : "Proposed by JAMNIK"}
        onChange={(max_tokens) => onChange({ ...value, max_tokens })}
      />
      {budget && !value.max_tokens && (
        <Fold title="Why this figure">
          <ul className="flex flex-col gap-1.5 text-[12.5px] leading-relaxed text-muted">
            {budget.basis.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
        </Fold>
      )}
      <Amount
        label="Largest conversation, in tokens"
        value={value.max_context ?? null}
        placeholder={budget?.context ? `${tokensText(budget.context)}, your own limit` : "No limit"}
        least={LEAST_CONTEXT}
        onChange={(max_context) => onChange({ ...value, max_context })}
      />
      {usd && usd.stop !== "never" && (
        <Amount
          cost
          label="Cost, in dollars, by the CLI's estimate"
          value={value.max_usd ?? null}
          placeholder={budget?.usd ? `${budget.usd}, your own limit` : "No limit"}
          onChange={(max_usd) => onChange({ ...value, max_usd })}
        />
      )}
      {budget?.problem ? (
        <Callout tone="refuted">
          {budget.problem} You set one in Settings, so this agent cannot start until you remove it.
        </Callout>
      ) : (
        <p className="text-[12px] leading-relaxed text-faint">
          {budget && notes(budget.holds, applied).join(" ")} These are JAMNIK's own limits. Your plan's are separate.
        </p>
      )}
    </div>
  );
}
