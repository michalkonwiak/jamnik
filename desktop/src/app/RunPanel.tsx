import { Modal } from "../ui/Modal";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import { tildify } from "../core/paths";
import type { Failure, Finding, Project, RunView } from "../core/protocol";
import {
  actions,
  formatSeconds,
  formatTokens,
  type StepState,
  statusLabel,
  statusTone,
  timeline,
} from "../core/runs";
import { Button, Callout, Clause, Empty, ErrorNote, Mono, Segmented, Stamp } from "../ui/kit";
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
      <div role="status" className="m-auto text-muted">
        Loading run…
      </div>
    );
  if (!run)
    return (
      <div className="mx-auto w-full max-w-[860px] px-10 pt-10">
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
    <div className="mx-auto flex max-w-[860px] flex-col gap-8 px-10 pt-10 pb-16">
      <header className="flex flex-col gap-4">
        <div className="flex items-center gap-2">
          <span className="eyebrow">
            {ran.provider} · {ran.name}
            {ran.effort ? ` · ${ran.effort}` : ""}
          </span>
          <span className="ml-auto">
            <Stamp tone={run.closed ? "neutral" : statusTone(run)}>{statusLabel(run)}</Stamp>
          </span>
        </div>
        <h1 className="display selectable line-clamp-3 text-[clamp(25px,4cqw,36px)] leading-[1.1]">
          {run.intent ?? `Run ${run.id}`}
        </h1>
        <div className="flex flex-wrap gap-2">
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
          {can.drop && (
            <Button onClick={() => setConfirm("drop")} disabled={act.isPending}>
              Drop run
            </Button>
          )}
        </div>
      </header>

      {confirm && (
        <Modal
          title={confirm === "drop" ? "Drop this run?" : "Apply changes?"}
          className="confirmation"
          onClose={() => setConfirm(null)}
        >
          <div className="overflow-auto p-5">
            <p className="text-sm font-medium wrap-anywhere">
              {project.name} · Run #{run.id}
            </p>
            <p className="mt-2 text-muted">
              {confirm === "drop"
                ? "This permanently removes the run’s worktree and branch. Unapplied changes will be lost."
                : "Apply this run’s changes to your checkout. They will remain uncommitted."}
            </p>
            <p className="selectable mt-3 break-all font-mono text-xs text-faint">
              {tildify(confirm === "drop" ? run.worktree : project.root)}
            </p>
            <div className="mt-6 flex justify-end gap-2">
              <Button onClick={() => setConfirm(null)}>Cancel</Button>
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
      {act.isPending && (
        <div role="status" className="text-muted">
          Updating run…
        </div>
      )}
      {can.take && (
        <p className="text-[13px] leading-relaxed text-muted">
          {run.report
            ? `${run.report.summary} Details under Evidence.`
            : run.status === "verified"
            ? "Checks passed. Review the changes before applying them to your checkout."
            : "Verification is incomplete or some checks failed. Review the evidence and changes before applying them."}
        </p>
      )}
      <Trace run={run} />

      <ErrorNote error={act.error} />
      {run.failure && (
        <FailureNote
          failure={run.failure}
          note={run.note}
          onRetry={() => act.mutate("retry")}
          busy={act.isPending}
        />
      )}
      {run.failure?.kind === "untrusted" && <TrustReview root={run.repo} />}
      {run.interrupted && !run.closed && (
        <Callout title="Interrupted">
          No process is driving this run. Resume continues from the last checkpoint ({run.phase}); Drop
          deletes its worktree and branch.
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

      <div className="flex flex-col gap-5">
        <div className="w-[min(380px,100%)]">
          <Segmented
            label="Section"
            value={tab}
            onChange={setTab}
            options={[
              { value: "evidence", label: "Evidence" },
              {
                value: "changes",
                label: changed === undefined ? "Changes" : `Changes · ${changed}`,
                disabled: run.closed !== null,
              },
              { value: "agent", label: "Agent" },
            ]}
          />
        </div>

        {tab === "evidence" &&
          (bundle ? (
            <>
              {run.report ? (
                <ReportView report={run.report} preexisting={run.preexisting} />
              ) : (
                <Evidence findings={findings} preexisting={run.preexisting} />
              )}
              {bundle.runs.length > 0 && (
                <Clause title="Check output tails" aside={bundle.runs.length}>
                  <div className="divide-y divide-line">
                    {bundle.runs.map((check, i) => (
                      <details key={i} className="py-2">
                        <summary className="cursor-pointer text-muted hover:text-ink">
                          <span className="mr-3 font-mono text-[12px] break-all">{check.command}</span>
                          <span className={check.exit_code === 0 ? "text-confirmed" : "text-refuted"}>
                            {check.timed_out
                              ? "Timed out"
                              : check.exit_code == null
                                ? "Failed to start"
                                : `Exit ${check.exit_code}`}
                          </span>
                          <span className="ml-2 text-faint">{formatSeconds(check.seconds)}</span>
                        </summary>
                        <div className="mt-2">
                          {check.tail ? (
                            <OutputText label={`Output tail for ${check.command}`} text={check.tail} />
                          ) : (
                            <Empty>No output.</Empty>
                          )}
                        </div>
                      </details>
                    ))}
                  </div>
                </Clause>
              )}
            </>
          ) : (
            <Empty>
              {run.status === "running"
                ? "Checks run as soon as the agent finishes its turn."
                : "This run ended before verification."}
            </Empty>
          ))}

        {tab === "changes" &&
          (diff.isPending ? (
            <Empty>Reading the worktree…</Empty>
          ) : diff.error ? (
            <div>
              <ErrorNote error={diff.error} />
              <Button onClick={() => void diff.refetch()}>Retry loading changes</Button>
            </div>
          ) : (
            <DiffView text={diff.data.text} truncated={diff.data.truncated} />
          ))}

        {tab === "agent" && <AgentNotes run={run} />}
      </div>
    </div>
  );

  const inspector = (
    <div className="flex flex-col gap-7 p-5">
      <section className="flex flex-col gap-3">
        <div className="eyebrow">Usage</div>
        <dl className="grid grid-cols-2 gap-y-3 border-y border-line py-3">
          <Stat label="Agent tokens" value={formatTokens(run.tokens)} />
          <Stat label="Cost" value={run.cost_usd ? `$${run.cost_usd.toFixed(2)}` : "—"} />
          <Stat label="Agent time" value={formatSeconds(run.agent_seconds)} />
          <Stat label="Fix rounds" value={`${run.rounds} of ${run.limits.max_rounds}`} />
        </dl>
        <Budget used={run.tokens} cap={run.limits.max_tokens} />
        <Calls project={project} run={run} />
      </section>
      <Clause title="Where">
        <dl className="flex flex-col gap-2.5 text-[12px]">
          <Field label="Agent" value={ran.provider} />
          <Field
            label={ran.confirmed ? "Model, as the CLI reported it" : "Model requested"}
            value={[ran.name, ran.effort].filter(Boolean).join(" · ")}
          />
          {!ran.confirmed && run.status !== "running" && (
            <p className="text-[11px] leading-relaxed text-faint">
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
      inspector={inspector}
      wide={wide}
      open={inspectorOpen}
      onClose={onCloseInspector}
    />
  );
}

const STATION: Record<StepState, string> = {
  done: "border-confirmed bg-confirmed",
  active: "border-running bg-surface",
  pending: "border-line-strong bg-surface",
  skipped: "border-line bg-surface",
  stopped: "border-inconclusive bg-inconclusive",
};

/** The run's phases as stations on a line; the active one carries a moving sweep. */
function Trace({ run }: { run: RunView }) {
  const steps = timeline(run);
  return (
    <ol aria-label="Run phases" className="grid grid-cols-6">
      {steps.map((s, i) => {
        const reached = s.state === "done" || s.state === "active" || s.state === "stopped";
        return (
          <li
            key={s.phase}
            className="relative flex flex-col gap-2.5"
            aria-current={s.state === "active" ? "step" : undefined}
          >
            <div className="relative flex h-3 items-center">
              {i > 0 && (
                <span
                  className={`absolute right-1/2 left-[-50%] h-px ${reached ? "bg-confirmed/60" : "bg-line-strong"} ${
                    s.state === "skipped"
                      ? "bg-[repeating-linear-gradient(90deg,var(--line-strong)_0_3px,transparent_3px_6px)]"
                      : ""
                  }`}
                />
              )}
              <span className={`relative z-10 mx-auto size-3 rounded-full border-2 ${STATION[s.state]}`}>
                {s.state === "active" && (
                  <span className="pulse absolute inset-[2px] rounded-full bg-running" />
                )}
              </span>
            </div>
            <span
              className={`text-center text-[11.5px] ${
                s.state === "active" || s.state === "stopped"
                  ? "font-semibold text-ink"
                  : s.state === "skipped"
                    ? "text-faint/70"
                    : s.state === "done"
                      ? "text-muted"
                      : "text-faint"
              }`}
            >
              {s.label}
              {s.phase === "fix" && run.rounds > 0 && <span className="font-mono"> ×{run.rounds}</span>}
              {s.state === "skipped" && <span className="sr-only"> (skipped)</span>}
            </span>
          </li>
        );
      })}
    </ol>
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
          <summary className="cursor-default text-[11.5px] text-faint">What the CLI said</summary>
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
      <div className="grid grid-cols-3 divide-x divide-line border-y border-line py-3">
        <Tally label="Confirmed" n={count("confirmed")} tone="text-confirmed" />
        <Tally label="Refuted" n={count("refuted")} tone="text-refuted" />
        <Tally label="Inconclusive" n={count("inconclusive")} tone="text-inconclusive" />
      </div>
      <Ledger>
        {findings.map((f) => (
          <Line
            key={f.id}
            id={f.id}
            note={
              <>
                {f.reason}
                {f.command && (
                  <>
                    {f.reason ? " · " : ""}
                    <Mono className="text-faint">{f.command}</Mono>
                  </>
                )}
                {preexisting.includes(f.id) && " · already failing before the run"}
              </>
            }
            trailing={<Stamp tone={f.verdict}>{f.verdict}</Stamp>}
          >
            <span className="selectable">{f.statement}</span>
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

function Tally({ label, n, tone }: { label: string; n: number; tone: string }) {
  return (
    <div className="flex flex-col gap-1 px-4 first:pl-0">
      <span className="eyebrow">{label}</span>
      <span className={`display text-[26px] tabular-nums ${n ? tone : "text-faint/60"}`}>{n}</span>
    </div>
  );
}

function Budget({ used, cap }: { used: number; cap: number }) {
  const share = Math.min(1, used / cap);
  return (
    <div
      className="flex flex-col gap-1.5"
      aria-label={`Token budget: ${formatTokens(used)} of ${formatTokens(cap)}`}
    >
      <div className="h-1.5 overflow-hidden rounded-full bg-sunken">
        <div
          className={`h-full rounded-full ${share > 0.85 ? "bg-refuted" : "bg-accent"}`}
          style={{ width: `${Math.max(share * 100, used ? 1.5 : 0)}%` }}
        />
      </div>
      <div className="flex justify-between font-mono text-[10.5px] text-faint">
        <span>budget</span>
        <span>
          {formatTokens(used)} / {formatTokens(cap)}
        </span>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="eyebrow">{label}</dt>
      <dd className="font-mono text-[13px] tabular-nums">{value}</dd>
    </div>
  );
}

function Field({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="eyebrow">{label}</dt>
      <dd className={`selectable break-all ${mono ? "font-mono text-[11.5px]" : ""}`}>{value}</dd>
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
    <ul aria-label="Model calls" className="flex flex-col gap-2.5 text-[12px]">
      {calls.data.map((c) => (
        <li key={c.id} className="flex flex-col">
          <span className="flex justify-between gap-3">
            <span>{ROLE_LABEL[c.role]}</span>
            <span className="tabular-nums">
              {c.input_tokens === null ? "—" : formatTokens(c.input_tokens + (c.output_tokens ?? 0))}
            </span>
          </span>
          <span className="flex justify-between gap-3 text-[11px] text-faint">
            <span className="truncate">
              {c.reported[0] ?? (c.model ? `${c.model}, requested` : "default model")}
            </span>
            <span className="shrink-0 tabular-nums">
              {c.ok ? formatSeconds(c.seconds) : `failed, ${formatSeconds(c.seconds)}`}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}
