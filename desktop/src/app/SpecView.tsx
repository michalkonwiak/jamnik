import { type ReactNode, useState } from "react";
import type { CompileResult, Criterion, Requirement } from "../core/protocol";
import { formatTokens, type Tone } from "../core/runs";
import { CopyButton } from "../ui/CopyButton";
import { Clause, Empty, Fold, Inline, Mark, Mono, Segmented, Status } from "../ui/kit";
import { OutputText } from "../ui/Output";

/** The compiled plan: what the agent will be told and how its work will be checked. What needs
 * the user comes first; what only the agent reads is folded away. */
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
    <article className="flex flex-col gap-9">
      <header className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-faint">
          <Status tone={result.ready ? "confirmed" : "refuted"}>{result.ready ? "Plan ready" : "Needs input"}</Status>
          <span className="capitalize">{spec.kind}</span>
          <span className={spec.risk === "high" ? "font-medium text-refuted" : ""}>{spec.risk} risk</span>
          <span>≈ {formatTokens(result.tokens)} tokens to the agent</span>
        </div>
        {spec.intent && !spec.raw.startsWith(spec.intent) && <h2 className="display selectable text-[clamp(19px,3cqw,25px)]">{spec.intent}</h2>}
        <Segmented
          look="tabs"
          label="View"
          value={tab}
          onChange={setTab}
          options={[
            { value: "spec", label: "Spec" },
            { value: "prompt", label: "Agent prompt" },
          ]}
        />
      </header>

      {tab === "prompt" ? (
        <div className="rise flex min-w-0 flex-col gap-1">
          <div className="self-end">
            <CopyButton label="Copy prompt" text={result.prompt} />
          </div>
          <OutputText label="Agent prompt" text={result.prompt} />
        </div>
      ) : (
        <div className="cascade flex flex-col gap-9">
          {spec.questions.length > 0 && (
            <Clause title="Open questions" aside={`${spec.questions.length} blocking`}>
              <ul className="flex flex-col gap-5">
                {spec.questions.map((q) => (
                  <li key={q.id} className="flex flex-col gap-2.5">
                    <span className="selectable text-[14px] font-medium">{q.text}</span>
                    <div className="flex flex-wrap gap-2">
                      {q.options.map((o) => (
                        <button
                          key={o}
                          type="button"
                          onClick={() => onAnswer(q.text, o)}
                          aria-pressed={answers[q.text] === o}
                          className="btn aria-pressed:bg-ink aria-pressed:text-accent-ink"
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
                  <Line
                    key={d.code + d.message}
                    id={d.code}
                    tone={d.severity === "error" ? "refuted" : d.severity === "warning" ? "inconclusive" : "neutral"}
                  >
                    <span className="selectable">
                      <Inline text={d.message} />
                    </span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          {spec.requirements.length > 0 && (
            <Clause title="Requirements">
              <Ledger>
                {spec.requirements.map((r) => (
                  <Line key={r.id} id={r.id} note={origin(r)}>
                    <span className="selectable">{r.text}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          <Clause title="Acceptance criteria">
            {spec.criteria.length === 0 ? (
              <Empty>No criteria.</Empty>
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

          {spec.assumptions.length > 0 && (
            <Clause title="Assumptions">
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
                    <span className="selectable">{o}</span>
                  </Line>
                ))}
              </Ledger>
            </Clause>
          )}

          <div className="flex flex-col gap-4">
            {spec.done.length > 0 && (
              <Fold title="Definition of done" count={spec.done.length}>
                <Ledger>
                  {spec.done.map((d, i) => (
                    <Line key={d} id={`D${i + 1}`}>
                      <span className="selectable">{d}</span>
                    </Line>
                  ))}
                </Ledger>
              </Fold>
            )}
            <Fold title="Files to read first" count={spec.files.length}>
              {spec.files.length === 0 ? (
                <Empty>The compiler matched no files.</Empty>
              ) : (
                <Ledger>
                  {spec.files.map((f, i) => (
                    <Line key={f.path} id={String(i + 1)} note={f.why}>
                      <Mono className="selectable">{f.path}</Mono>
                    </Line>
                  ))}
                </Ledger>
              )}
            </Fold>
            {spec.facts.length > 0 && (
              <Fold title="Facts from the repository" count={spec.facts.length}>
                <Ledger>
                  {spec.facts.map((f) => (
                    <Line key={f.id} id={f.id} note={f.source}>
                      <span className="selectable">{f.claim}</span>
                    </Line>
                  ))}
                </Ledger>
              </Fold>
            )}
          </div>
        </div>
      )}
    </article>
  );
}

/** Numbered lines with the id in the margin, like clauses in a specification. */
export function Ledger({ children }: { children: ReactNode }) {
  return <ol className="grid grid-cols-[fit-content(150px)_minmax(0,1fr)_auto] gap-x-5 gap-y-3.5">{children}</ol>;
}

export function Line({
  id,
  tone,
  note,
  children,
  trailing,
}: {
  id: string;
  /** The outcome of this line, when it has one. */
  tone?: Tone;
  note?: ReactNode;
  children: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <li className="col-span-3 grid grid-cols-subgrid">
      <span className="flex min-w-6 items-start gap-2.5 pt-[3px] font-mono text-[10.5px] leading-4 text-faint">
        {tone && <Mark tone={tone} className="mt-[2px]" />}
        {id}
      </span>
      <div className="flex min-w-0 flex-col gap-0.5 text-[13.5px] leading-relaxed">
        {children}
        {note && <span className="selectable text-[12px] text-faint">{note}</span>}
      </div>
      {trailing && <span className="pt-0.5 text-[12px] text-muted">{trailing}</span>}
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
