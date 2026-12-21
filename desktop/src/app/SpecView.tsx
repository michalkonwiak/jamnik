import { useState } from "react";
import type { CompileResult, Criterion } from "../core/protocol";
import { formatTokens } from "../core/runs";
import { Badge, Empty, Mono, Section } from "../ui/kit";

/** The compiled spec: what the agent will be told, and how the result will be checked. */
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
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={result.ready ? "confirmed" : "refuted"}>
          {result.ready ? "Ready" : "Needs input"}
        </Badge>
        <Badge>{spec.kind}</Badge>
        <Badge tone={spec.risk === "high" ? "refuted" : spec.risk === "medium" ? "running" : "neutral"}>
          {spec.risk} risk
        </Badge>
        <span className="text-2xs text-faint">
          compile #{result.compile_id} · prompt ≈ {formatTokens(result.tokens)} tokens
        </span>
        <div className="ml-auto flex gap-0.5 rounded-md bg-sunken p-0.5">
          {(["spec", "prompt"] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`h-6 rounded px-2.5 text-[12px] font-medium ${
                tab === t ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"
              }`}
            >
              {t === "spec" ? "Spec" : "Agent prompt"}
            </button>
          ))}
        </div>
      </div>

      {tab === "prompt" ? (
        <pre className="selectable overflow-x-auto rounded-lg border border-line bg-sunken p-4 font-mono text-[12px] leading-relaxed whitespace-pre-wrap">
          {result.prompt}
        </pre>
      ) : (
        <>
          {spec.intent && <p className="selectable text-[14px] leading-relaxed">{spec.intent}</p>}

          {spec.questions.length > 0 && (
            <Section title="Open questions">
              <ul className="flex flex-col gap-3">
                {spec.questions.map((q) => (
                  <li key={q.id} className="flex flex-col gap-1.5">
                    <span className="selectable text-[13px] font-medium">{q.text}</span>
                    <div className="flex flex-wrap gap-1.5">
                      {q.options.map((o) => (
                        <button
                          key={o}
                          type="button"
                          onClick={() => onAnswer(q.text, o)}
                          className={`rounded-md border px-2 py-0.5 text-[12px] ${
                            answers[q.text] === o
                              ? "border-accent bg-accent-soft text-ink"
                              : "border-line-strong text-muted hover:text-ink"
                          }`}
                        >
                          {o}
                        </button>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {spec.diagnostics.length > 0 && (
            <Section title="Diagnostics" aside={errors.length ? `${errors.length} blocking` : null}>
              <ul className="flex flex-col gap-1">
                {spec.diagnostics.map((d) => (
                  <li key={d.code + d.message} className="flex gap-2 text-[12.5px]">
                    <Mono
                      className={
                        d.severity === "error"
                          ? "text-refuted"
                          : d.severity === "warning"
                            ? "text-running"
                            : "text-faint"
                      }
                    >
                      {d.code}
                    </Mono>
                    <span className="selectable text-muted">{d.message}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section title="Acceptance criteria" aside={`${spec.criteria.length}`}>
            {spec.criteria.length === 0 ? (
              <Empty>No criteria.</Empty>
            ) : (
              <ul className="flex flex-col divide-y divide-line rounded-lg border border-line">
                {spec.criteria.map((c) => (
                  <li key={c.id} className="flex flex-col gap-1 px-3 py-2">
                    <div className="flex items-baseline gap-2">
                      <Mono className="text-faint">{c.id}</Mono>
                      <span className="selectable text-[13px]">{c.statement}</span>
                    </div>
                    <span className="selectable pl-8 text-2xs text-faint">{checkText(c)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          {spec.done.length > 0 && (
            <Section title="Definition of done">
              <ul className="flex flex-col gap-1">
                {spec.done.map((d) => (
                  <li key={d} className="selectable text-[12.5px] text-muted">
                    {d}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section title="Files to read first" aside={`${spec.files.length}`}>
            {spec.files.length === 0 ? (
              <Empty>The compiler found no matching files.</Empty>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {spec.files.map((f) => (
                  <li key={f.path} className="flex flex-col">
                    <Mono className="selectable text-ink">{f.path}</Mono>
                    <span className="text-2xs text-faint">{f.why}</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          {spec.facts.length > 0 && (
            <Section title="Facts from the repository" aside={`${spec.facts.length}`}>
              <ul className="flex flex-col gap-1.5">
                {spec.facts.map((f) => (
                  <li key={f.id} className="flex flex-col">
                    <span className="selectable text-[12.5px]">{f.claim}</span>
                    <Mono className="text-faint">{f.source}</Mono>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {spec.assumptions.length > 0 && (
            <Section title="Assumptions">
              <ul className="flex flex-col gap-1.5">
                {spec.assumptions.map((a) => (
                  <li key={a.text} className="flex flex-col">
                    <span className="selectable text-[12.5px]">{a.text}</span>
                    <span className="text-2xs text-faint">{a.reason}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </>
      )}
    </div>
  );
}

function checkText(c: Criterion): string {
  const check = c.check;
  switch (check.kind) {
    case "command":
      return `Checked by running ${check.command}`;
    case "test":
      return `Needs a new test: ${check.description}`;
    case "observe":
      return `Checked by observation: ${check.how}`;
    case "scope":
      return [
        check.allowed.length ? `only ${check.allowed.join(", ")}` : "",
        check.forbidden.length ? `never ${check.forbidden.join(", ")}` : "",
      ]
        .filter(Boolean)
        .join("; ")
        .replace(/^/, "Checked against the diff: ");
  }
}
