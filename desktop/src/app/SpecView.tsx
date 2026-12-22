import { CopyButton } from "../ui/CopyButton";
import { type ReactNode, useState } from "react";
import type { CompileResult, Criterion, Requirement } from "../core/protocol";
import { formatTokens } from "../core/runs";
import { Clause, Inline, Mono, Segmented, Stamp } from "../ui/kit";
import { OutputText } from "../ui/Output";

/** The compiled spec, set as a sheet: what the agent will be told and how it will be checked. */
export function SpecView({
  result,
  answers,
  onAnswer,
}: {
  result: CompileResult;
  answers: Record<string, string>;
  onAnswer: (question: string, answer: string) => void;
}) {
  const { spec } = result;
  const [tab, setTab] = useState<"spec" | "prompt">("spec");
  const errors = spec.diagnostics.filter((d) => d.severity === "error");
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-[17px] font-semibold tracking-tight">Review the plan</h2>
          <div className="w-[200px]">
            <Segmented
              label="View"
              value={tab}
              onChange={setTab}
              options={[
                { value: "spec", label: "Spec" },
                { value: "prompt", label: "Agent prompt" },
              ]}
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Stamp tone={result.ready ? "confirmed" : "refuted"}>
            {result.ready ? "plan ready" : "needs input"}
          </Stamp>
          <Stamp>{spec.kind}</Stamp>
          <Stamp tone={spec.risk === "high" ? "refuted" : spec.risk === "medium" ? "running" : "neutral"}>
            {spec.risk} risk
          </Stamp>
        </div>
        <dl className="grid grid-cols-[.8fr_1fr_1.7fr] divide-x divide-line border-y border-line py-3">
          <Meta label="Compile" value={`#${result.compile_id}`} />
          <Meta label="Prompt" value={`≈ ${formatTokens(result.tokens)} tokens`} />
          <Meta label="Checks" value={`${spec.criteria.length} criteria · ${spec.done.length} checks`} />
        </dl>
      </header>

      {tab === "prompt" ? (
        <div className="flex min-w-0 flex-col gap-1">
          <div className="self-end">
            <CopyButton label="Copy prompt" text={result.prompt} />
          </div>
          <OutputText label="Agent prompt" text={result.prompt} />
        </div>
      ) : (
        <>
          {spec.intent && (
            <p className="selectable display text-[22px] leading-snug text-ink">{spec.intent}</p>
          )}

          {spec.questions.length > 0 && (
            <Clause title="Open questions" aside={`${spec.questions.length} blocking`}>
              <ul className="flex flex-col gap-4">
                {spec.questions.map((q) => (
                  <li key={q.id} className="flex flex-col gap-2">
                    <span className="selectable text-[13.5px] font-medium">{q.text}</span>
                    <div className="flex flex-wrap gap-1.5">
                      {q.options.map((o) => (
                        <button
                          key={o}
                          type="button"
                          onClick={() => onAnswer(q.text, o)}
                          aria-pressed={answers[q.text] === o}
                          className={`rounded-[7px] border px-2.5 py-1 text-[12.5px] transition-colors ${
                            answers[q.text] === o
                              ? "border-accent bg-accent-soft text-ink"
                              : "border-line-strong text-muted hover:border-faint hover:text-ink"
                          }`}
                        >
                          {o}
                        </button>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            </Clause>
          )}

          {spec.diagnostics.length > 0 && (
            <Clause title="Diagnostics" aside={errors.length ? `${errors.length} blocking` : "advisory"}>
              <Ledger>
                {spec.diagnostics.map((d) => (
                  <Line key={d.code + d.message} id={d.code} idTone={d.severity}>
                    <span className="selectable text-muted">
                      <Inline text={d.message} />
                    </span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          {spec.requirements.length > 0 && (
            <Clause title="Requirements" aside={spec.requirements.length}>
              <Ledger>
                {spec.requirements.map((r) => (
                  <Line key={r.id} id={r.id} note={origin(r)}>
                    <span className="selectable">{r.text}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          <Clause title="Acceptance criteria" aside={spec.criteria.length}>
            {spec.criteria.length === 0 ? (
              <p className="text-[12.5px] text-faint">No criteria.</p>
            ) : (
              <Ledger>
                {spec.criteria.map((c) => (
                  <Line key={c.id} id={c.id} note={checkText(c)}>
                    <span className="selectable">{c.statement}</span>
                  </Line>
                ))}
              </Ledger>
            )}
          </Clause>

          {spec.done.length > 0 && (
            <Clause title="Definition of done" aside={spec.done.length}>
              <Ledger>
                {spec.done.map((d, i) => (
                  <Line key={d} id={`D${i + 1}`}>
                    <span className="selectable text-muted">{d}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          <Clause title="Read first" aside={spec.files.length}>
            {spec.files.length === 0 ? (
              <p className="text-[12.5px] text-faint">The compiler matched no files.</p>
            ) : (
              <Ledger>
                {spec.files.map((f, i) => (
                  <Line key={f.path} id={String(i + 1).padStart(2, "0")} note={f.why}>
                    <Mono className="selectable text-ink">{f.path}</Mono>
                  </Line>
                ))}
              </Ledger>
            )}
          </Clause>

          {spec.facts.length > 0 && (
            <Clause title="Facts from the repository" aside={spec.facts.length}>
              <Ledger>
                {spec.facts.map((f) => (
                  <Line key={f.id} id={f.id} note={f.source}>
                    <span className="selectable">{f.claim}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          {spec.assumptions.length > 0 && (
            <Clause title="Assumptions" aside={spec.assumptions.length}>
              <Ledger>
                {spec.assumptions.map((a, i) => (
                  <Line key={a.text} id={`A${i + 1}`} note={a.reason}>
                    <span className="selectable">{a.text}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          {spec.out_of_scope.length > 0 && (
            <Clause title="Out of scope">
              <Ledger>
                {spec.out_of_scope.map((o, i) => (
                  <Line key={o} id={`X${i + 1}`}>
                    <span className="selectable text-muted">{o}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}
        </>
      )}
    </article>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1 px-3 first:pl-0 last:pr-0">
      <dt className="eyebrow">{label}</dt>
      <dd className="font-mono text-[12px]">{value}</dd>
    </div>
  );
}

/** Numbered lines with the id in the margin, like clauses in a specification. */
export function Ledger({ children }: { children: ReactNode }) {
  return <ol className="flex flex-col">{children}</ol>;
}

export function Line({
  id,
  idTone,
  note,
  children,
  trailing,
}: {
  id: string;
  idTone?: "error" | "warning" | "info";
  note?: ReactNode;
  children: ReactNode;
  trailing?: ReactNode;
}) {
  const tone = idTone === "error" ? "text-refuted" : idTone === "warning" ? "text-running" : "text-faint";
  return (
    <li className="grid grid-cols-[64px_1fr_auto] gap-x-3 border-b border-line/70 py-2.5 last:border-b-0">
      <span className={`pt-px font-mono text-[11px] ${tone}`}>{id}</span>
      <div className="flex min-w-0 flex-col gap-0.5 text-[13px] leading-relaxed">
        {children}
        {note && <span className="selectable text-[11.5px] text-faint">{note}</span>}
      </div>
      <div className="flex items-start">{trailing}</div>
    </li>
  );
}

function origin(r: Requirement): string {
  switch (r.origin.kind) {
    case "stated":
      return `from the request: “${r.origin.quote}”`;
    case "repo":
      return `from the repository, ${r.origin.fact}`;
    case "answered":
      return `your answer: ${r.origin.answer}`;
  }
}

function checkText(c: Criterion): string {
  const check = c.check;
  switch (check.kind) {
    case "command":
      return `checked by running ${check.command}`;
    case "test":
      return `needs a new test: ${check.description}`;
    case "observe":
      return `checked by observation: ${check.how}`;
    case "scope": {
      const parts = [
        check.allowed.length ? `only ${check.allowed.join(", ")}` : "",
        check.forbidden.length ? `never ${check.forbidden.join(", ")}` : "",
        check.keep_tests ? "existing tests unchanged" : "",
      ].filter(Boolean);
      return `checked against the diff: ${parts.join("; ") || "scope"}`;
    }
  }
}
