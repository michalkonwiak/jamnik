import type { Advice, Behavior, Report, ReportItem, Standing } from "../core/protocol";
import type { Tone } from "../core/runs";
import { Callout, Clause, Empty, Inline, Mono } from "../ui/kit";
import { OutputText } from "../ui/Output";
import { Ledger, Line } from "./SpecView";

// The change report from the Core (ADR 0023): advice first, then what needs the person, then what
// changed in behavior, then what was confirmed. The Core decides every status; this only
// lays them out.

const ADVICE_TONE: Record<Advice, "refuted" | "confirmed" | "neutral"> = {
  hold: "refuted",
  read: "neutral",
  take: "confirmed",
};

const LEVEL: Record<Report["level"], string> = { fast: "Fast", standard: "Standard", deep: "Deep" };

const STANDING: Record<Standing, { tone: Tone; label: string }> = {
  problem: { tone: "refuted", label: "problem" },
  decide: { tone: "running", label: "your call" },
  risk: { tone: "inconclusive", label: "possible" },
  unverified: { tone: "inconclusive", label: "unverified" },
  confirmed: { tone: "confirmed", label: "confirmed" },
};

export function ReportView({
  report,
  preexisting,
  decided = true,
}: {
  report: Report;
  preexisting: string[];
  /** False while the summary stands next to the buttons that act on it. */
  decided?: boolean;
}) {
  const open = report.items.filter((i) => i.status !== "confirmed");
  const confirmed = report.items.filter((i) => i.status === "confirmed");
  return (
    <div className="flex flex-col gap-9">
      <div className="flex flex-col gap-3">
        {decided && <Callout tone={ADVICE_TONE[report.advice]} title={report.summary} />}
        <p className="text-[12.5px] leading-relaxed text-faint">
          {report.level === "fast"
            ? "Fast verification: only the tests that depend on the change ran."
            : `${LEVEL[report.level]} verification.`}
          {report.not_run.map((n) => (
            <span key={n} className="block">
              Not run: {n}
            </span>
          ))}
        </p>
      </div>
      {open.length > 0 && (
        <Clause title="Needs you" aside={open.length}>
          <Ledger>
            {open.map((item) => (
              <ItemLine key={item.id} item={item} preexisting={preexisting.includes(item.id)} />
            ))}
          </Ledger>
        </Clause>
      )}
      {report.behavior && <BehaviorDelta behavior={report.behavior} />}
      {confirmed.length > 0 && (
        <Clause title="Confirmed" aside={confirmed.length}>
          <Ledger>
            {confirmed.map((item) => (
              <ItemLine key={item.id} item={item} preexisting={false} />
            ))}
          </Ledger>
        </Clause>
      )}
    </div>
  );
}

function ItemLine({ item, preexisting }: { item: ReportItem; preexisting: boolean }) {
  const standing = STANDING[item.status];
  const detail = item.status !== "confirmed";
  return (
    <Line
      id={item.id}
      tone={standing.tone}
      note={
        <>
          <span className="text-muted">{item.source}</span>
          {item.reason && <span className="ml-3">{item.reason}</span>}
          {item.basis === "model" && <span className="ml-3">a model's opinion, not a check</span>}
          {preexisting && <span className="ml-3">already failing before the run</span>}
          {detail && item.action && <span className="mt-1 block text-[13px] text-ink">{item.action}</span>}
          {detail && item.limits && <span className="block">{item.limits}</span>}
        </>
      }
      trailing={detail && standing.label}
    >
      <span className="selectable">
        <Inline text={item.title} />
      </span>
      {detail && item.output && (
        <div className="order-last mt-1.5">
          <OutputText label={`Output of ${item.source}`} text={item.output} />
        </div>
      )}
    </Line>
  );
}

const SECTIONS: { key: keyof Behavior; title: string; hint: string }[] = [
  { key: "added", title: "Added", hint: "The change's tests that fail on the code before it." },
  { key: "added_files", title: "Added", hint: "Test files that do not load before the change." },
  { key: "changed", title: "Changed", hint: "Earlier tests the change edited; their old form fails now." },
  { key: "removed", title: "Removed", hint: "Earlier tests the change removed; their old form fails now." },
  { key: "untested", title: "Untested", hint: "Changed code no test reaches." },
];

function BehaviorDelta({ behavior }: { behavior: Behavior }) {
  const shown = SECTIONS.map((s) => ({ ...s, values: (behavior[s.key] as string[] | null) ?? [] })).filter(
    (s) => s.values.length > 0,
  );
  return (
    <Clause title="Behavior" aside="compare with your request">
      {shown.length === 0 && behavior.added !== null && <Empty>No test shows a change in behavior.</Empty>}
      {shown.map((s) => (
        <div key={s.key} className="flex flex-col gap-1">
          <p className="flex flex-wrap items-baseline gap-x-3 text-[13px]">
            <span className="font-medium">{s.title}</span>
            <span className="text-[12px] text-faint">{s.hint}</span>
          </p>
          <ul className="flex flex-col gap-0.5">
            {s.values.map((v) => (
              <li key={v} className="selectable break-all">
                <Mono>{v}</Mono>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {behavior.notes.map((n) => (
        <Empty key={n}>{n}</Empty>
      ))}
      <Empty>Behavior that no test checks does not appear here.</Empty>
    </Clause>
  );
}
