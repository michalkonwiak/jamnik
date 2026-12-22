import { save } from "@tauri-apps/plugin-dialog";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { call } from "../core/client";
import { PROVIDER_LABEL } from "../core/models";
import type { Bucket, Project, Totals, UsageFilter, UsageReport, Workflow } from "../core/protocol";
import { formatSeconds, formatTokens } from "../core/runs";
import {
  change,
  costText,
  defaultBucket,
  formatCost,
  type Metric,
  type Range,
  resetText,
  ROLE_LABEL,
  share,
  spendParts,
  since,
  windowLabel,
} from "../core/usage";
import { Button, Clause, ErrorNote, Inching, Inline, Quiet, Segmented } from "../ui/kit";
import { keys } from "./core";
import { UsageChart } from "./UsageChart";

const RANGES: { value: Range; label: string }[] = [
  { value: "7", label: "7 days" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "all", label: "All" },
];
const PAGE = 12;

/** What the model calls JAMNIK started cost, and what they brought. */
export function UsageView({
  project,
  projects,
  onOpenRun,
}: {
  project: Project;
  projects: Project[];
  onOpenRun: (project: Project, id: number) => void;
}) {
  const [range, setRange] = useState<Range>("30");
  const [bucket, setBucket] = useState<Bucket>("day");
  const [everywhere, setEverywhere] = useState(false);
  const [model, setModel] = useState("");
  const [metric, setMetric] = useState<Metric>("tokens");

  const scope: UsageFilter = {
    since: since(range, new Date()),
    repo: everywhere ? null : project.root,
  };
  const [provider, name] = model ? (JSON.parse(model) as [string, string | null]) : [null, null];
  const filter: UsageFilter = { ...scope, provider, model: name };
  const query = (f: UsageFilter) => ({
    queryKey: [...keys.usage, f, bucket],
    queryFn: () => call("usage.report", { filter: f, bucket }),
    placeholderData: keepPreviousData,
  });
  const report = useQuery(query(filter));
  // The model menu lists the models of the whole range, also while one of them is picked.
  const models = useQuery(query(scope)).data?.by_model ?? [];
  const exported = useMutation({
    mutationFn: async () => {
      const path = await save({
        title: "Export model calls",
        defaultPath: "jamnik-usage.csv",
        filters: [
          { name: "CSV", extensions: ["csv"] },
          { name: "JSON", extensions: ["json"] },
        ],
      });
      if (path) await call("usage.export", { filter, path });
      return path;
    },
  });
  const data = report.data;

  return (
    <div className="document min-w-0 flex-1 overflow-y-auto">
      <div className="sheet flex !max-w-[1140px] flex-col gap-10 !pt-7">
        <header className="flex flex-col gap-3">
          <h1 className="sr-only">Usage</h1>
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              label="Range"
              value={range}
              options={RANGES}
              onChange={(r) => {
                setRange(r);
                setBucket(defaultBucket(r));
              }}
            />
            <Segmented
              label="Projects"
              value={everywhere ? "all" : "one"}
              options={[
                { value: "one", label: project.name },
                { value: "all", label: "All projects" },
              ]}
              onChange={(v) => setEverywhere(v === "all")}
            />
            <select
              aria-label="Model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="field h-8 max-w-52 !text-[12.5px]"
            >
              <option value="">All models</option>
              {models
                .filter((m) => m.model !== null)
                .map((m) => {
                  const key = JSON.stringify([m.provider, m.model]);
                  return (
                    <option key={key + m.confirmed} value={key}>
                      {m.model}
                    </option>
                  );
                })}
            </select>
            <Button
              className="ml-auto"
              disabled={!data?.totals.calls || exported.isPending}
              onClick={() => exported.mutate()}
            >
              Export
            </Button>
          </div>
          {exported.data && (
            <p role="status" className="selectable text-[12px] text-muted">
              Saved {exported.data}
            </p>
          )}
          <ErrorNote error={exported.error} />
        </header>

        {report.isError && !data ? (
          <div>
            <ErrorNote error={report.error} />
            <Button className="mt-3" onClick={() => void report.refetch()}>
              Retry loading usage
            </Button>
          </div>
        ) : !data ? (
          <Inching label="Loading usage…" />
        ) : data.totals.calls === 0 ? (
          <div className="flex max-w-xl flex-col gap-3 text-[13.5px] leading-relaxed text-muted">
            <p className="display text-[28px] text-ink">
              {data.first_call === null
                ? "No model calls recorded yet."
                : "No model calls match these filters."}
            </p>
            <p>
              JAMNIK records each call it starts: the agent's turns, model compiles, and reviews. Sessions you
              run in a terminal yourself are not counted.
            </p>
          </div>
        ) : (
          <div
            className={`flex flex-col gap-12 transition-opacity duration-150 ${report.isPlaceholderData ? "opacity-60" : ""}`}
          >
            <Headline data={data} />
            <section className="flex flex-col gap-5">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <Segmented
                  look="tabs"
                  label="Measure"
                  value={metric}
                  options={[
                    { value: "tokens", label: "Tokens" },
                    { value: "seconds", label: "Time" },
                    {
                      value: "cost_usd",
                      label: "Cost",
                      disabled: data.totals.cost_usd === null,
                      title: data.totals.cost_usd === null ? "No CLI reported a cost" : undefined,
                    },
                  ]}
                  onChange={setMetric}
                />
                <Segmented
                  label="Group by"
                  value={bucket}
                  options={[
                    { value: "day", label: "Daily" },
                    { value: "week", label: "Weekly" },
                    { value: "month", label: "Monthly" },
                  ]}
                  onChange={setBucket}
                />
                {metric === "tokens" && (
                  <div className="ml-auto flex gap-4 text-[12px] text-muted">
                    <Key color="var(--series-agent)">Agent</Key>
                    <Key color="var(--series-own)">JAMNIK</Key>
                  </div>
                )}
              </div>
              <UsageChart
                periods={data.periods}
                metric={metric === "cost_usd" && data.totals.cost_usd === null ? "tokens" : metric}
                bucket={bucket}
              />
            </section>
            <StandsOut filter={filter} projects={projects} onOpenRun={onOpenRun} />
            <Breakdown data={data} />
            {data.workflows.length > 0 && <Workflows rows={data.workflows} />}
            {everywhere && data.by_project.length > 1 && (
              <Clause title="Projects">
                <Table head={["Project", "Tokens", "Share", "Calls", "Cost"]}>
                  {data.by_project.map((p) => (
                    <Line
                      key={p.repo}
                      name={p.name}
                      title={p.repo}
                      cells={[
                        formatTokens(p.totals.tokens),
                        share(p.totals.tokens, data.totals.tokens),
                        p.totals.calls,
                        costText(p.totals),
                      ]}
                    />
                  ))}
                </Table>
              </Clause>
            )}
            <Tasks data={data} projects={projects} onOpenRun={onOpenRun} />
          </div>
        )}
        <PlanLimits />
      </div>
    </div>
  );
}

/** Observations over the record. Each says what it rests on and opens the runs behind it. */
function StandsOut({
  filter,
  projects,
  onOpenRun,
}: {
  filter: UsageFilter;
  projects: Project[];
  onOpenRun: (project: Project, id: number) => void;
}) {
  const seen = useQuery({
    queryKey: [...keys.usage, "insights", filter],
    queryFn: () => call("usage.insights", { filter }),
    placeholderData: keepPreviousData,
  });
  if (seen.error) return <ErrorNote error={seen.error} />;
  if (!seen.data?.found.length) return null;
  const { found, runs, itemised } = seen.data;
  return (
    <Clause title="What stands out">
      <ul className="flex flex-col">
        {found.map((i) => (
          <li key={i.text} className="flex flex-col gap-1 border-t border-line py-3.5 first:border-t-0 first:pt-0">
            <p className="selectable max-w-[78ch] text-[14px] leading-relaxed wrap-anywhere">{i.text}</p>
            {i.try_this && <p className="max-w-[78ch] text-[12.5px] leading-relaxed text-muted">{i.try_this}</p>}
            <p className="flex max-w-[78ch] flex-wrap gap-x-3 text-[12px] leading-relaxed text-faint">
              <span>{i.rests_on}</span>
              {i.runs.map((r) => {
                const owner = projects.find((p) => p.root === r.repo);
                return owner ? (
                  <Quiet key={r.id} onClick={() => onOpenRun(owner, r.id)}>
                    Run #{r.id}
                  </Quiet>
                ) : (
                  <span key={r.id}>Run #{r.id}</span>
                );
              })}
            </p>
          </li>
        ))}
      </ul>
      {itemised < runs && (
        <p className="text-[12px] text-faint">
          {runs - itemised} of {runs} runs have no list of what the agent read, so they count only by their totals.
        </p>
      )}
    </Clause>
  );
}

function Headline({ data }: { data: UsageReport }) {
  const { totals, previous, delivery } = data;
  return (
    <div className="flex flex-col gap-5">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-7 @2xl:grid-cols-[1.35fr_1fr_1fr_1fr] @2xl:items-end">
        <Figure
          lead
          label="Tokens processed"
          value={formatTokens(totals.tokens)}
          note={change(totals.tokens, previous?.tokens)}
        />
        <Figure label="Model time" value={formatSeconds(totals.seconds)} note={change(totals.seconds, previous?.seconds)} />
        <Figure
          label="Cost, estimated by the CLI"
          value={costText(totals)}
          note={totals.calls_without_cost ? null : change(totals.cost_usd, previous?.cost_usd)}
        />
        <Figure
          label="Tokens per taken change"
          value={delivery.tokens_per_taken === null ? "—" : formatTokens(delivery.tokens_per_taken)}
          note={
            delivery.taken
              ? [
                  `${delivery.taken} of ${delivery.runs} runs taken`,
                  delivery.cost_per_taken !== null && formatCost(delivery.cost_per_taken),
                ]
                  .filter(Boolean)
                  .join(", ")
              : "nothing taken yet"
          }
        />
      </dl>
      <p className="max-w-[90ch] text-[12px] leading-relaxed text-faint">
        Every model call reads the conversation again, so tokens processed are many times what an agent took in.{" "}
        {previous && previous.calls > 0 && "Changes compare with the same number of days before. "}
        {totals.cost_usd !== null
          ? "Cost is what the tokens would cost at API prices, not what a subscription bills. "
          : "The CLIs did not report a cost for these calls. JAMNIK does not guess one. "}
        {totals.cost_usd !== null &&
          totals.calls_without_cost > 0 &&
          "≥ marks a total that leaves out calls with no reported cost. "}
        {delivery.taken > 0 && "Tokens per taken change include failed and dropped work."}
      </p>
    </div>
  );
}

function Figure({ label, value, note, lead }: { label: string; value: string; note: string | null; lead?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dd className={`display ${lead ? "text-[clamp(40px,7cqw,72px)]" : "text-[26px]"}`}>{value}</dd>
      <dt className="order-last mt-1.5 text-[12.5px] text-muted">{label}</dt>
      <dd className="order-last text-[12px] text-faint">{note ?? "\u00a0"}</dd>
    </div>
  );
}

/** Where the tokens went: by kind of work, and by kind of token. */
function Breakdown({ data }: { data: UsageReport }) {
  const { totals } = data;
  const part = (n: number | null, of: number) =>
    n === null ? "Not reported" : `${formatTokens(n)} (${share(n, of)})`;
  return (
    <>
      <Clause title="Where the tokens went">
        <Table head={["Work", "Tokens", "Share", "Calls", "Time", "Cost"]}>
          {data.by_role.map((r) => (
            <Line
              key={r.role}
              name={
                <Key color={r.own ? "var(--series-own)" : "var(--series-agent)"}>{ROLE_LABEL[r.role]}</Key>
              }
              cells={row(r.totals, totals)}
            />
          ))}
        </Table>
        <dl className="flex flex-wrap gap-x-8 gap-y-2 text-[12.5px]">
          {spendParts({
            fresh_input: totals.input_tokens - (totals.cached_input_tokens ?? 0),
            cached_input: totals.cached_input_tokens,
            output: totals.output_tokens,
            reasoning: null,
          }).map((p) => (
            <Pair key={p.label} name={p.label} value={part(p.tokens, totals.tokens)} />
          ))}
          <Pair name="Thinking, inside the output" value={part(totals.reasoning_tokens, totals.output_tokens)} />
        </dl>
      </Clause>
      <Clause title="Models">
        <Table head={["Model", "Tokens", "Share", "Calls", "Time", "Cost"]}>
          {data.by_model.map((m) => (
            <Line
              key={`${m.provider} ${m.model} ${m.confirmed}`}
              name={m.model ?? "Default model"}
              detail={`${PROVIDER_LABEL[m.provider] ?? m.provider}${m.confirmed ? "" : ", as requested; not reported back"}`}
              cells={row(m.totals, totals)}
            />
          ))}
        </Table>
      </Clause>
    </>
  );
}

const row = (t: Totals, all: Totals) => [
  formatTokens(t.tokens),
  share(t.tokens, all.tokens),
  t.failed ? `${t.calls} (${t.failed} failed)` : t.calls,
  formatSeconds(t.seconds),
  costText(t),
];

function Workflows({ rows }: { rows: Workflow[] }) {
  return (
    <Clause title="What each setup delivers">
      <Table head={["Setup", "Runs", "Verified", "First try", "Taken", "Dropped", "Tokens per run"]}>
        {rows.map((w) => (
          <Line
            key={[w.provider, w.model, w.effort, w.level].join()}
            name={w.model ?? "Default model"}
            detail={[
              PROVIDER_LABEL[w.provider] ?? w.provider,
              w.effort && `${w.effort} effort`,
              w.level && `${w.level} checks`,
            ]
              .filter(Boolean)
              .join(", ")}
            cells={[w.runs, w.verified, w.first_pass, w.taken, w.dropped, formatTokens(w.tokens_per_run)]}
          />
        ))}
      </Table>
      {rows.some((w) => w.runs < 10) && (
        <p className="text-[12px] text-faint">Setups with few runs say little about which one is better.</p>
      )}
    </Clause>
  );
}

function Tasks({
  data,
  projects,
  onOpenRun,
}: {
  data: UsageReport;
  projects: Project[];
  onOpenRun: (project: Project, id: number) => void;
}) {
  const [order, setOrder] = useState<"recent" | "tokens">("recent");
  const [limit, setLimit] = useState(PAGE);
  const tasks =
    order === "recent" ? data.tasks : [...data.tasks].sort((a, b) => b.totals.tokens - a.totals.tokens);
  return (
    <Clause
      title="Tasks"
      aside={
        <Segmented
          label="Order tasks"
          value={order}
          options={[
            { value: "recent", label: "Recent" },
            { value: "tokens", label: "Most tokens" },
          ]}
          onChange={setOrder}
        />
      }
    >
      <Table head={["Task", "Tokens", "Fix turns", "Time", "Cost"]}>
        {tasks.slice(0, limit).map((t) => {
          const owner = projects.find((p) => p.root === t.repo);
          return (
          <Line
            key={`${t.run_id} ${t.compile_id}`}
            name={
              t.run_id !== null && owner ? (
                <button
                  type="button"
                  className="inline text-left font-medium hover:underline"
                  onClick={() => onOpenRun(owner, t.run_id!)}
                >
                  {t.intent ?? `Run ${t.run_id}`}
                </button>
              ) : (
                (t.intent ?? (t.run_id === null ? "Compile" : `Run ${t.run_id}`))
              )
            }
            detail={[
              new Date(t.at * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" }),
              t.run_id === null ? "compiled only" : (t.closed ?? t.status?.replaceAll("_", " ")),
            ]
              .filter(Boolean)
              .join(", ")}
            cells={[
              formatTokens(t.totals.tokens),
              t.run_id === null ? "" : t.rounds,
              formatSeconds(t.totals.seconds),
              costText(t.totals),
            ]}
          />
          );
        })}
      </Table>
      {tasks.length > limit && (
        <Button className="self-start" onClick={() => setLimit(limit + 40)}>
          Show more ({tasks.length - limit})
        </Button>
      )}
    </Clause>
  );
}

/** The provider's own numbers, or why there are none. Asked only when this view is open. */
function PlanLimits() {
  const limits = useQuery({
    queryKey: keys.limits,
    queryFn: () => call("usage.limits", {}),
    staleTime: 60_000,
  });
  return (
    <Clause
      title="Plan limits"
      aside={
        <Quiet disabled={limits.isFetching} onClick={() => void limits.refetch()}>
          {limits.isFetching ? "Checking…" : "Check again"}
        </Quiet>
      }
    >
      <ErrorNote error={limits.error} />
      {limits.isPending && <Inching label="Asking the installed CLIs…" />}
      <div className="grid gap-x-10 gap-y-6 @xl:grid-cols-2">
        {limits.data?.map((p) => (
          <section key={p.name} className="flex flex-col gap-3" aria-label={p.label}>
            <h4 className="text-[13px] font-medium">
              {p.label}
              {p.plan && <span className="font-normal text-faint capitalize"> {p.plan}</span>}
            </h4>
            {p.windows.map((w) => (
              <div key={w.minutes} className="flex flex-col gap-1.5 text-[12.5px]">
                <div className="flex justify-between gap-3">
                  <span className="text-muted">{windowLabel(w)}</span>
                  <span >{Math.round(w.used_percent)}% used</span>
                </div>
                <div className="h-1 bg-ink/10" aria-hidden>
                  <div
                    className={`h-full transition-[width] duration-500 ease-(--out) ${w.used_percent >= 90 ? "bg-refuted" : "bg-ink"}`}
                    style={{ width: `${Math.min(100, w.used_percent)}%` }}
                  />
                </div>
                {w.resets_at !== null && (
                  <span className="text-[12px] text-faint">{resetText(w.resets_at, Date.now() / 1000)}</span>
                )}
              </div>
            ))}
            {!p.windows.length && p.reason && (
              <p className="text-[12.5px] leading-relaxed text-muted">
                <Inline text={p.reason} />
              </p>
            )}
          </section>
        ))}
      </div>
    </Clause>
  );
}

function Key({ color, children }: { color: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="size-2 shrink-0" style={{ background: color }} />
      {children}
    </span>
  );
}

function Pair({ name, value }: { name: string; value: string }) {
  return (
    <div className="flex gap-2">
      <dt className="text-faint">{name}</dt>
      <dd >{value}</dd>
    </div>
  );
}

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="text-faint">
            {head.map((h, i) => (
              <th key={h} className={`pb-1.5 font-normal ${i ? "pl-5 text-right whitespace-nowrap" : "text-left"}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

function Line({
  name,
  detail,
  title,
  cells,
}: {
  name: ReactNode;
  detail?: string;
  title?: string;
  cells: (string | number)[];
}) {
  return (
    <tr className="border-t border-line align-top">
      <td className="w-full max-w-0 min-w-40 py-2" title={title}>
        <div className="truncate">{name}</div>
        {detail && <div className="truncate text-[12px] text-faint">{detail}</div>}
      </td>
      {cells.map((c, i) => (
        <td key={i} className="py-2 pl-5 text-right whitespace-nowrap text-muted first-of-type:text-ink">
          {c}
        </td>
      ))}
    </tr>
  );
}
