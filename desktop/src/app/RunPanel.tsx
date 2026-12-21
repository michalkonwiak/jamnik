import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import type { Finding, Project, RunView } from "../core/protocol";
import {
  actions,
  formatSeconds,
  formatTokens,
  type StepState,
  statusLabel,
  statusTone,
  timeline,
} from "../core/runs";
import { Badge, Button, Empty, ErrorNote, Mono, Section } from "../ui/kit";
import { keys, useRuns } from "./core";

export function RunPanel({ project, runId }: { project: Project; runId: number }) {
  const runs = useRuns(project.root);
  const run = runs.data?.find((r) => r.id === runId);
  if (runs.isPending) return <div className="flex-1" />;
  if (!run)
    return (
      <div className="px-8">
        <ErrorNote error={runs.error ?? new Error(`Run #${runId} is not in this project.`)} />
      </div>
    );
  return <Run project={project} run={run} />;
}

function Run({ project, run }: { project: Project; run: RunView }) {
  const client = useQueryClient();
  const [taken, setTaken] = useState<string[] | null>(null);
  const can = actions(run);
  const params = { repo: project.root, run_id: run.id };
  const refresh = () => client.invalidateQueries({ queryKey: keys.runs(project.root) });

  const act = useMutation({
    mutationFn: async (action: "cancel" | "resume" | "take" | "drop") => {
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
      }
    },
    onSettled: refresh,
  });

  const bundle = run.bundle;
  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col gap-6 overflow-y-auto px-8 pb-10">
        <header className="flex flex-wrap items-center gap-3">
          <h1 className="text-[20px] font-semibold tracking-tight">Run #{run.id}</h1>
          <Badge tone={run.closed ? "neutral" : statusTone(run)}>{statusLabel(run)}</Badge>
          <div className="ml-auto flex gap-2">
            {can.cancel && (
              <Button variant="danger" onClick={() => act.mutate("cancel")} disabled={act.isPending}>
                Cancel
              </Button>
            )}
            {can.resume && (
              <Button variant="primary" onClick={() => act.mutate("resume")} disabled={act.isPending}>
                Resume
              </Button>
            )}
            {can.drop && (
              <Button onClick={() => act.mutate("drop")} disabled={act.isPending}>
                Drop
              </Button>
            )}
            {can.take && (
              <Button variant="primary" onClick={() => act.mutate("take")} disabled={act.isPending}>
                Take changes
              </Button>
            )}
          </div>
        </header>
        <ErrorNote error={act.error} />

        <Timeline run={run} />

        {run.interrupted && !run.closed && (
          <p className="rounded-md border border-line bg-sunken px-3 py-2 text-[12.5px] text-muted">
            No process is driving this run. Resume continues from the last checkpoint ({run.phase}
            ); Drop deletes its worktree and branch.
          </p>
        )}
        {taken && (
          <p className="rounded-md border border-confirmed/30 bg-confirmed-soft px-3 py-2 text-[12.5px] text-confirmed">
            Applied {taken.length} file{taken.length === 1 ? "" : "s"} to your checkout, uncommitted.
            Review them with <Mono>git diff</Mono>.
          </p>
        )}

        {bundle ? (
          <>
            <Findings title="Acceptance criteria" findings={bundle.criteria} />
            <Findings title="Definition of done" findings={bundle.checks} preexisting={run.preexisting} />
          </>
        ) : (
          <Section title="Verification">
            <Empty>
              {run.status === "running"
                ? "Checks run after the agent finishes."
                : "This run ended before verification."}
            </Empty>
          </Section>
        )}

        {run.review && (
          <Section title="Review" aside={run.review.approve ? "approved" : "changes requested"}>
            {run.review.findings.length === 0 ? (
              <Empty>No findings.</Empty>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {run.review.findings.map((f) => (
                  <li key={f.file + f.problem} className="flex flex-col">
                    <Mono className="text-ink">{f.file}</Mono>
                    <span className="selectable text-[12.5px] text-muted">{f.problem}</span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        )}

        {run.message && (
          <Section title="Agent's summary">
            <p className="selectable text-[13px] leading-relaxed whitespace-pre-wrap text-muted">
              {run.message}
            </p>
          </Section>
        )}
        {run.note && (
          <Section title="Note">
            <p className="selectable text-[13px] text-muted">{run.note}</p>
          </Section>
        )}
      </div>

      <aside className="flex w-72 shrink-0 flex-col gap-6 overflow-y-auto border-l border-line bg-canvas/50 px-5 pb-6">
        <Section title="Usage">
          <dl className="grid grid-cols-2 gap-x-3 gap-y-2">
            <Stat label="Agent tokens" value={formatTokens(run.tokens)} />
            <Stat label="Cost" value={run.cost_usd ? `$${run.cost_usd.toFixed(2)}` : "—"} />
            <Stat label="Agent time" value={formatSeconds(run.agent_seconds)} />
            <Stat label="Fix rounds" value={`${run.rounds} / ${run.limits.max_rounds}`} />
          </dl>
          <p className="text-2xs leading-4 text-faint">
            As reported by the agent CLI. Budget: {formatTokens(run.limits.max_tokens)} tokens
            {run.limits.max_usd ? `, $${run.limits.max_usd}` : ""}.
          </p>
        </Section>

        <Section title="Changed files" aside={bundle ? `${bundle.changed_files.length}` : null}>
          {bundle && bundle.changed_files.length > 0 ? (
            <ul className="flex flex-col gap-1">
              {bundle.changed_files.map((f) => (
                <li key={f}>
                  <Mono className="selectable break-all text-ink">{f}</Mono>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>{bundle ? "No changes." : "Not known yet."}</Empty>
          )}
        </Section>

        <Section title="Where">
          <dl className="flex flex-col gap-2 text-[12px]">
            <Field label="Agent" value={run.model ? `${run.agent} · ${run.model}` : run.agent} />
            {!run.closed && <Field label="Branch" value={run.branch} mono />}
            {!run.closed && <Field label="Worktree" value={run.worktree} mono />}
            <Field label="Base" value={run.base.slice(0, 12)} mono />
            {run.commit && <Field label="Commit" value={run.commit.slice(0, 12)} mono />}
          </dl>
        </Section>
      </aside>
    </div>
  );
}

const STEP: Record<StepState, string> = {
  done: "bg-confirmed",
  active: "bg-running pulse",
  pending: "bg-line-strong",
  skipped: "bg-line",
  stopped: "bg-inconclusive",
};

function Timeline({ run }: { run: RunView }) {
  return (
    <ol className="grid grid-cols-6 gap-1.5" aria-label="Run phases">
      {timeline(run).map((s) => (
        <li key={s.phase} className="flex flex-col gap-1.5">
          <span className={`h-1 rounded-full ${STEP[s.state]}`} />
          <span
            className={`text-2xs font-medium ${
              s.state === "active" || s.state === "stopped"
                ? "text-ink"
                : s.state === "skipped"
                  ? "text-faint line-through decoration-line-strong"
                  : "text-muted"
            }`}
          >
            {s.label}
            {s.phase === "fix" && run.rounds > 0 && ` ×${run.rounds}`}
          </span>
        </li>
      ))}
    </ol>
  );
}

function Findings({
  title,
  findings,
  preexisting = [],
}: {
  title: string;
  findings: Finding[];
  preexisting?: string[];
}) {
  if (findings.length === 0) return null;
  const count = (v: Finding["verdict"]) => findings.filter((f) => f.verdict === v).length;
  return (
    <Section
      title={title}
      aside={`${count("confirmed")} confirmed · ${count("refuted")} refuted · ${count("inconclusive")} inconclusive`}
    >
      <ul className="flex flex-col divide-y divide-line rounded-lg border border-line">
        {findings.map((f) => (
          <li key={f.id} className="flex flex-col gap-1 px-3 py-2">
            <div className="flex items-center gap-2">
              <Badge tone={f.verdict}>{f.verdict}</Badge>
              <span className="selectable text-[13px]">{f.statement}</span>
              {preexisting.includes(f.id) && (
                <span className="ml-auto text-2xs text-faint">failed before the run too</span>
              )}
            </div>
            {f.reason && <span className="selectable text-2xs text-faint">{f.reason}</span>}
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-2xs text-faint">{label}</dt>
      <dd className="font-mono text-[13px] tabular-nums">{value}</dd>
    </div>
  );
}

function Field({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex flex-col">
      <dt className="text-2xs text-faint">{label}</dt>
      <dd className={`selectable break-all ${mono ? "font-mono text-[11.5px]" : ""}`}>{value}</dd>
    </div>
  );
}
