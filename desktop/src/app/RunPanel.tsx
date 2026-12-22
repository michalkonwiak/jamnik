import { Modal } from "../ui/Modal";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { call } from "../core/client";
import { tildify } from "../core/paths";
import type { Failure, Finding, Project, RunView } from "../core/protocol";
import {
  actions,
  formatSeconds,
  formatTokens,
  statusLabel,
  statusTone,
  timeline,
} from "../core/runs";
import { type Mood, useWidth } from "../ui/Dog";
import { Button, Callout, Clause, Dog, Empty, ErrorNote, Fold, Glyph, Inching, Inline, Mono, Segmented, Status } from "../ui/kit";
import { choiceLabel, runModel } from "../core/models";
import { ROLE_LABEL } from "../core/usage";
import { OutputText } from "../ui/Output";
import { keys, useRuns } from "./core";
import { DiffView } from "./DiffView";
import { ReportView } from "./ReportView";
import { Workspace } from "./layout";
import { Ledger, Line } from "./SpecView";
import { TrustReview } from "./TrustPanel";

interface Props {
  project: Project;
  runId: number;
  wide: boolean;
  inspectorOpen: boolean;
  onCloseInspector: () => void;
  onStarted: (runId: number) => void;
  onChanges: () => void;
}

export function RunPanel(props: Props) {
  const runs = useRuns(props.project.root);
  const listed = runs.data?.find((r) => r.id === props.runId);
  // The list holds the latest runs; search also opens older ones.
  const older = useQuery({
    queryKey: [...keys.runs(props.project.root), props.runId],
    queryFn: () => call("runs.show", { repo: props.project.root, run_id: props.runId }),
    enabled: runs.isSuccess && !listed,
  });
  const run = listed ?? older.data;
  if (runs.isPending || (!run && older.isLoading))
    return (
      <Inching label="Loading run…" className="m-auto" />
    );
  if (!run)
    return (
      <div className="sheet w-full">
        <ErrorNote error={runs.error ?? older.error} />
      </div>
    );
  return <Run {...props} run={run} />;
}

type Tab = "evidence" | "changes" | "agent";

function Run({ project, run, wide, inspectorOpen, onCloseInspector, onStarted, onChanges }: Props & { run: RunView }) {
  const client = useQueryClient();
  const [selectedTab, setTab] = useState<Tab>("evidence");
  const tab = selectedTab === "changes" && run.closed ? "evidence" : selectedTab;
  const [taken, setTaken] = useState<string[] | null>(null);
  const [confirm, setConfirm] = useState<"drop" | "take" | null>(null);
  const can = actions(run);
  const ran = runModel(run);
  const params = { repo: project.root, run_id: run.id };
  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.openRuns });
    return client.invalidateQueries({ queryKey: keys.runs(project.root) });
  };

  const act = useMutation({
    mutationFn: async (action: "cancel" | "resume" | "take" | "drop" | "retry") => {
      switch (action) {
        case "cancel":
          await call("runs.cancel", params);
          return;
        case "resume":
          await call("runs.resume", params);
          return;
        case "take":
          setTaken((await call("runs.take", params)).files);
          return;
        case "drop":
          await call("runs.drop", params);
          return;
        case "retry": {
          const agent = run.agent === "codex" ? "codex" : "claude";
          const { run_id } = await call("runs.start", {
            repo: project.root,
            compile_id: run.compile_id,
            agent,
            agent_model: run.model,
            effort: run.effort,
            reviewer: run.reviewer,
            max_rounds: run.limits.max_rounds,
            max_tokens: run.limits.max_tokens,
            max_usd: run.limits.max_usd,
          });
          onStarted(run_id);
          return;
        }
      }
    },
    onSettled: refresh,
  });

  const diff = useQuery({
    queryKey: ["diff", project.root, run.id, run.phase, run.rounds, run.status],
    queryFn: () => call("runs.diff", params),
    enabled: tab === "changes" && run.closed === null,
  });

  const bundle = run.bundle;
  const findings = bundle ? [...bundle.criteria, ...bundle.checks] : [];
  const changed = bundle?.changed_files.length;

  const main = (
    <div className="sheet flex flex-col gap-9">
      <header className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-faint">
          <Status tone={run.closed ? "neutral" : statusTone(run)}>{statusLabel(run)}</Status>
          <span>
            {ran.provider} {ran.name}
            {ran.effort ? `, ${ran.effort}` : ""}
          </span>
          <span >Run #{run.id}</span>
        </div>
        <h1 data-carried className="display selectable line-clamp-4 w-fit text-[clamp(23px,4cqw,34px)]">
          {run.intent ?? `Run ${run.id}`}
        </h1>
      </header>
      <Trace run={run} />

      <div className="flex flex-col gap-3 empty:hidden">
        <ErrorNote error={act.error} />
        {run.failure && (
          <FailureNote failure={run.failure} note={run.note} onRetry={() => act.mutate("retry")} busy={act.isPending} />
        )}
        {run.failure?.kind === "untrusted" && <TrustReview root={run.repo} />}
        {run.interrupted && !run.closed && (
          <Callout title="Interrupted">
            No process is driving this run. Resume continues from the last checkpoint ({run.phase}); Drop deletes its
            worktree and branch.
          </Callout>
        )}
        {taken && (
          <Callout
            tone="confirmed"
            title={`Applied ${taken.length} file${taken.length === 1 ? "" : "s"}`}
            actions={<Button onClick={onChanges}>Review and commit</Button>}
          >
            The change is in your checkout, uncommitted.
          </Callout>
        )}
        {run.closed === "dropped" && !taken && (
          <Callout title="Dropped">This run's worktree and branch were deleted.</Callout>
        )}
      </div>

      <div className="flex flex-col gap-7">
        <Segmented
          look="tabs"
          label="Section"
          value={tab}
          onChange={setTab}
          options={[
            { value: "evidence", label: "Evidence" },
            { value: "changes", label: "Changes", count: changed, disabled: run.closed !== null },
            { value: "agent", label: "Agent" },
          ]}
        />
        <div key={tab} className="rise flex min-w-0 flex-col gap-8">
          {tab === "evidence" &&
            (bundle ? (
              <>
                {run.report ? (
                  <ReportView report={run.report} preexisting={run.preexisting} decided={!can.take} />
                ) : (
                  <Evidence findings={findings} preexisting={run.preexisting} />
                )}
                {bundle.runs.length > 0 && (
                  <Fold title="Check output" count={bundle.runs.length}>
                    <ul className="flex flex-col gap-1">
                      {bundle.runs.map((check, i) => (
                        <li key={i}>
                          <details>
                            <summary className="flex list-none items-baseline gap-3 py-1 hover:text-ink">
                              <Glyph
                                name={check.exit_code === 0 ? "check" : "cross"}
                                className={`self-center ${check.exit_code === 0 ? "text-confirmed" : "text-refuted"}`}
                              />
                              <Mono className="min-w-0 flex-1 break-all">{check.command}</Mono>
                              <span className="shrink-0 text-[12px] text-faint">
                                {check.timed_out
                                  ? "Timed out"
                                  : check.exit_code == null
                                    ? "Failed to start"
                                    : `Exit ${check.exit_code}`}
                                , {formatSeconds(check.seconds)}
                              </span>
                            </summary>
                            <div className="mt-2 mb-3">
                              {check.tail ? (
                                <OutputText label={`Output tail for ${check.command}`} text={check.tail} />
                              ) : (
                                <Empty>No output.</Empty>
                              )}
                            </div>
                          </details>
                        </li>
                      ))}
                    </ul>
                  </Fold>
                )}
              </>
            ) : (
              <Empty>
                {run.status === "running" && !run.interrupted
                  ? "Checks run as soon as the agent finishes its turn."
                  : "This run stopped before verification."}
              </Empty>
            ))}

          {tab === "changes" &&
            (diff.isPending ? (
              <Inching label="Reading the worktree…" />
            ) : diff.error ? (
              <div className="flex flex-col items-start gap-3">
                <ErrorNote error={diff.error} />
                <Button onClick={() => void diff.refetch()}>Retry loading changes</Button>
              </div>
            ) : (
              <DiffView text={diff.data.text} truncated={diff.data.truncated} />
            ))}

          {tab === "agent" && <AgentNotes run={run} />}
        </div>
      </div>

      {confirm && (
        <Modal
          title={confirm === "drop" ? "Drop this run?" : "Apply changes?"}
          className="confirmation"
          onClose={() => setConfirm(null)}
        >
          <div className="flex flex-col gap-3 overflow-auto px-6 pb-6">
            <p className="leading-relaxed text-muted">
              {confirm === "drop"
                ? "This permanently removes the run’s worktree and branch. Unapplied changes will be lost."
                : "Apply this run’s changes to your checkout. They will remain uncommitted."}
            </p>
            <Mono className="selectable break-all text-faint">
              {tildify(confirm === "drop" ? run.worktree : project.root)}
            </Mono>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setConfirm(null)}>
                Cancel
              </Button>
              <Button
                variant={confirm === "drop" ? "danger" : "primary"}
                disabled={!can[confirm] || act.isPending}
                onClick={() => {
                  act.mutate(confirm);
                  setConfirm(null);
                }}
              >
                {confirm === "drop" ? "Delete worktree" : "Apply to checkout"}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );

  // The one decision this run waits for stays in reach wherever the evidence is scrolled to.
  const footer = (can.cancel || can.resume || can.take || can.drop) && (
    <div role="group" aria-label="Decision" className="rise flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-t border-line bg-surface px-[clamp(18px,3vw,40px)] py-3">
      <p className="min-w-40 flex-1 text-[13px] leading-snug text-muted" role={act.isPending ? "status" : undefined}>
        {act.isPending
          ? "Updating run…"
          : can.take
            ? (run.report?.summary ??
              (run.status === "verified"
                ? "Checks passed. Review the changes before applying them to your checkout."
                : "Verification is incomplete or some checks failed. Review the evidence before applying the changes."))
            : can.cancel
              ? "The agent edits its own copy. Your checkout stays as it is."
              : can.resume
                ? "Nothing is lost: the run stopped at a checkpoint."
                : "This run left nothing to take."}
      </p>
      <div className="flex flex-wrap gap-2">
        {can.drop && (
          <Button variant="ghost" onClick={() => setConfirm("drop")} disabled={act.isPending}>
            Drop run
          </Button>
        )}
        {can.cancel && (
          <Button variant="danger" onClick={() => act.mutate("cancel")} disabled={act.isPending}>
            Cancel run
          </Button>
        )}
        {can.resume && (
          <Button variant="primary" onClick={() => act.mutate("resume")} disabled={act.isPending}>
            Resume from {run.phase}
          </Button>
        )}
        {can.take && (
          <Button variant="primary" onClick={() => setConfirm("take")} disabled={act.isPending}>
            Take changes
          </Button>
        )}
      </div>
    </div>
  );

  const inspector = (
    <div className="flex h-full flex-col gap-8 overflow-y-auto p-5">
      <section aria-label="Usage" className="flex flex-col gap-5">
        <div>
          <div className="display text-[30px]">{formatTokens(run.tokens)}</div>
          <div className="text-[12px] text-faint">agent tokens of {formatTokens(run.limits.max_tokens)} allowed</div>
          <Budget used={run.tokens} cap={run.limits.max_tokens} />
        </div>
        <dl className="flex flex-col gap-2 text-[12.5px]">
          <Stat label="Agent time" value={formatSeconds(run.agent_seconds)} />
          <Stat label="Fix rounds" value={`${run.rounds} of ${run.limits.max_rounds}`} />
          <Stat label="Cost" value={run.cost_usd ? `$${run.cost_usd.toFixed(2)}` : "not reported"} />
        </dl>
      </section>
      <Calls project={project} run={run} />
      <Clause title="Where">
        <dl className="flex flex-col gap-3 text-[12.5px]">
          <Field
            label={ran.confirmed ? "Model, as the CLI reported it" : "Model requested"}
            value={[ran.name, ran.effort].filter(Boolean).join(", ")}
          />
          {!ran.confirmed && run.status !== "running" && (
            <p className="-mt-2 text-[12px] leading-relaxed text-faint">
              {ran.provider} did not report which model answered.
            </p>
          )}
          {run.reviewer && <Field label="Reviewer" value={choiceLabel(run.reviewer)} />}
          {!run.closed && <Field label="Branch" value={run.branch} mono />}
          {!run.closed && <Field label="Worktree" value={tildify(run.worktree)} mono />}
          <Field label="Base" value={run.base.slice(0, 12)} mono />
          {run.commit && <Field label="Commit" value={run.commit.slice(0, 12)} mono />}
          <Field label="Spec" value={`compile #${run.compile_id}`} mono />
        </dl>
      </Clause>
    </div>
  );

  return (
    <Workspace
      main={main}
      footer={footer}
      inspector={inspector}
      wide={wide}
      open={inspectorOpen}
      onClose={onCloseInspector}
    />
  );
}

/** How far the run got: the dog walks from phase to phase and stands where the work stands. */
function Trace({ run }: { run: RunView }) {
  const steps = timeline(run);
  const [track, width] = useWidth<HTMLOListElement>();
  const now = steps.findLastIndex((s) => s.state === "active" || s.state === "stopped" || s.state === "done");
  const reach = (width * (now + 1)) / steps.length;
  const active = steps.find((s) => s.state === "active")?.phase;
  const work = active && AT_WORK[active];
  const good = run.status === "verified" && run.closed !== "dropped";
  return (
    <div className="relative">
      {width > 0 && (
        <Dog
          height={44}
          reach={reach}
          at={0}
          mood={work ? work.mood : good ? "glad" : "still"}
          bone={good}
          className="relative z-10 translate-y-px"
        />
      )}
      {work && width > 0 && <Working key={active} says={work.says} reach={reach} width={width} />}
      <ol ref={track} aria-label="Run phases" className="grid grid-cols-5 border-t border-line-strong">
        {steps.map((s) => (
          <li
            key={s.phase}
            aria-current={s.state === "active" ? "step" : undefined}
            className={`relative pt-2.5 pr-1 text-right text-[12.5px] transition-colors duration-200 before:absolute before:top-0 before:right-0 before:h-1.5 before:w-px before:bg-line-strong ${
              s.state === "active" || s.state === "stopped"
                ? "font-semibold text-ink"
                : s.state === "done"
                  ? "text-ink"
                  : "text-faint"
            }`}
          >
            {s.label}
            {s.phase === "fix" && run.rounds > 0 && <span > ×{run.rounds}</span>}
            {s.state === "skipped" && <span className="block text-[11px] leading-tight">not needed</span>}
            {s.state === "stopped" && <span className="block text-[11px] leading-tight font-normal text-muted">stopped</span>}
          </li>
        ))}
      </ol>
    </div>
  );
}

type Phase = ReturnType<typeof timeline>[number]["phase"];

/** What the dog does in a phase, and what it says at the start, after a minute, and after five. */
type AtWork = { mood: Mood; says: [string, string, string] };

const AT_WORK: Partial<Record<Phase, AtWork>> = {
  execute: { mood: "digging", says: ["Working, digging in…", "Still digging…", "This one is buried deep…"] },
  verify: { mood: "sniffing", says: ["Sniffing out what broke…", "Still sniffing…", "Checking every corner…"] },
  fix: { mood: "digging", says: ["Digging again…", "Still digging…", "This one is buried deep…"] },
  review: { mood: "sniffing", says: ["A second nose is on it…", "Still sniffing…", "Reading every line…"] },
  finish: { mood: "walking", says: ["Bringing it back…", "Bringing it back…", "Bringing it back…"] },
};

/** Stands in front of the dog, or above its back once that is where the room is. */
function Working({ says, reach, width }: { says: AtWork["says"]; reach: number; width: number }) {
  const [age, setAge] = useState(0);
  useEffect(() => {
    const timers = [setTimeout(() => setAge(1), 60_000), setTimeout(() => setAge(2), 300_000)];
    return () => timers.forEach(clearTimeout);
  }, []);
  const ahead = reach < width / 2;
  return (
    <span
      aria-hidden
      className="absolute text-[12.5px] text-muted"
      style={ahead ? { top: 14, left: Math.max(reach, 88) + 36 } : { top: -2, left: 18 }}
    >
      {says[age]}
    </span>
  );
}

const FAILURE_TITLE: Record<Failure["kind"], string> = {
  limit: "The agent hit its usage limit",
  auth: "The agent CLI is not signed in",
  missing: "The agent CLI was not found",
  timeout: "The agent ran out of time",
  untrusted: "The repository is not trusted for this run",
  unsupported: "The agent CLI version does not fit this JAMNIK",
  other: "The agent stopped with an error",
};

function FailureNote({
  failure,
  note,
  onRetry,
  busy,
}: {
  failure: Failure;
  note: string | null;
  onRetry: () => void;
  busy: boolean;
}) {
  return (
    <Callout
      tone="refuted"
      title={FAILURE_TITLE[failure.kind]}
      actions={
        <Button onClick={onRetry} disabled={busy}>
          Retry with the same spec
        </Button>
      }
    >
      <p>{failure.advice}</p>
      {note && (
        <details className="mt-2">
          <summary className="link w-fit text-[12px]">What the CLI said</summary>
          <OutputText label="CLI output" text={note} />
        </details>
      )}
    </Callout>
  );
}

function Evidence({ findings, preexisting }: { findings: Finding[]; preexisting: string[] }) {
  const count = (v: Finding["verdict"]) => findings.filter((f) => f.verdict === v).length;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-[13px] text-muted">
        {count("confirmed")} confirmed, {count("refuted")} refuted, {count("inconclusive")} inconclusive.
      </p>
      <Ledger>
        {findings.map((f) => (
          <Line
            key={f.id}
            id={f.id}
            tone={f.verdict}
            trailing={f.verdict}
            note={
              <>
                {f.reason}
                {f.command && (
                  <Mono className={`text-faint ${f.reason ? "ml-2" : ""}`}>{f.command}</Mono>
                )}
                {preexisting.includes(f.id) && " Already failing before the run."}
              </>
            }
          >
            <span className="selectable">
              <Inline text={f.statement} />
            </span>
          </Line>
        ))}
      </Ledger>
    </div>
  );
}

function AgentNotes({ run }: { run: RunView }) {
  if (!run.message && !run.note && !run.review) return <Empty>The agent has not reported yet.</Empty>;
  return (
    <div className="flex flex-col gap-6">
      {run.message && (
        <Clause title="Agent's summary">
          <OutputText prose label="Agent summary" text={run.message} />
        </Clause>
      )}
      {run.review && (
        <Clause title="Review" aside={run.review.approve ? "approved" : "changes requested"}>
          {run.review.findings.length === 0 ? (
            <Empty>No findings.</Empty>
          ) : (
            <Ledger>
              {run.review.findings.map((f, i) => (
                <Line key={f.file + f.problem} id={`R${i + 1}`} note={<Mono>{f.file}</Mono>}>
                  <span className="selectable">{f.problem}</span>
                </Line>
              ))}
            </Ledger>
          )}
        </Clause>
      )}
      {run.note && !run.failure && (
        <Clause title="Note">
          <OutputText prose label="Agent note" text={run.note} />
        </Clause>
      )}
    </div>
  );
}

function Budget({ used, cap }: { used: number; cap: number }) {
  const part = Math.min(1, used / cap);
  return (
    <div aria-hidden className="mt-2.5 h-1 bg-ink/10">
      <div
        className={`h-full origin-left transition-[scale] duration-500 ease-(--out) ${part > 0.85 ? "bg-refuted" : "bg-ink"}`}
        style={{ scale: `${Math.max(part, used ? 0.01 : 0)} 1` }}
      />
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-faint">{label}</dt>
      <dd >{value}</dd>
    </div>
  );
}

function Field({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-[12px] text-faint">{label}</dt>
      <dd className={`selectable break-all ${mono ? "font-mono text-[11px]" : ""}`}>{value}</dd>
    </div>
  );
}

/** Every model call of this task, JAMNIK's own included. */
function Calls({ project, run }: { project: Project; run: RunView }) {
  const calls = useQuery({
    queryKey: [...keys.usage, "calls", run.id, run.phase, run.rounds, run.status],
    queryFn: () =>
      call("usage.calls", { repo: project.root, run_id: run.id, compile_id: run.compile_id }),
    placeholderData: keepPreviousData,
  });
  if (calls.error) return <ErrorNote error={calls.error} />;
  if (!calls.data?.length) return null;
  return (
    <Clause title="Model calls">
    <ul aria-label="Model calls" className="flex flex-col gap-3 text-[12.5px]">
      {calls.data.map((c) => (
        <li key={c.id} className="flex flex-col">
          <span className="flex justify-between gap-3">
            <span>{ROLE_LABEL[c.role]}</span>
            <span >
              {c.input_tokens === null ? "—" : formatTokens(c.input_tokens + (c.output_tokens ?? 0))}
            </span>
          </span>
          <span className="flex justify-between gap-3 text-[12px] text-faint">
            <span className="truncate">
              {c.reported[0] ?? (c.model ? `${c.model}, requested` : "default model")}
            </span>
            <span className="shrink-0">
              {c.ok ? formatSeconds(c.seconds) : `failed, ${formatSeconds(c.seconds)}`}
            </span>
          </span>
        </li>
      ))}
    </ul>
    </Clause>
  );
}
