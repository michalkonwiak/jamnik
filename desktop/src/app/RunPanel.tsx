import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import { answers } from "../core/modes";
import { runModel } from "../core/models";
import { tildify } from "../core/paths";
import type { Finding, Mode, Project, RunView } from "../core/protocol";
import { actions, formatSeconds, statusLabel, statusTone, timeline } from "../core/runs";
import { useWidth } from "../ui/Dog";
import { Button, Callout, Dog, Empty, ErrorNote, Fold, Glyph, Inching, Inline, Mono, Segmented, Status } from "../ui/kit";
import { Modal } from "../ui/Modal";
import { OutputText } from "../ui/Output";
import { AnswerPanel } from "./AnswerPanel";
import type { Basis } from "./Composer";
import { keys, useRuns } from "./core";
import { DiffView } from "./DiffView";
import { FollowUp } from "./FollowUp";
import { Said, useOpenFile } from "./OpenFile";
import { ReportView } from "./ReportView";
import { Activity, AT_WORK, Busy, FailureNote, From, OverBudget, RunDetails, SoFar, useRunActions, Working } from "./run-parts";
import { Workspace } from "./layout";
import { Ledger, Line } from "./SpecView";
import { TrustReview } from "./TrustPanel";

export interface RunProps {
  project: Project;
  runId: number;
  wide: boolean;
  inspectorOpen: boolean;
  onCloseInspector: () => void;
  onStarted: (runId: number) => void;
  onChanges: () => void;
  onTask: (text: string, mode: Mode | null, basis?: Basis) => void;
}

export function RunPanel(props: RunProps) {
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
  return answers(run.mode) ? <AnswerPanel {...props} run={run} /> : <Run {...props} run={run} />;
}

type Tab = "evidence" | "changes";

/** A change, or a run of the checks: what came of it, then the diff and the evidence. */
function Run({ project, run, wide, inspectorOpen, onCloseInspector, onStarted, onChanges, onTask }: RunProps & { run: RunView }) {
  // With nothing checked there is no evidence, and the change itself comes first.
  const bare = run.help === "direct" && !run.bundle;
  const [pickedTab, setTab] = useState<Tab | null>(null);
  const selectedTab = pickedTab ?? (bare ? "changes" : "evidence");
  const checksOnly = run.mode === "verify";
  const tab = selectedTab === "changes" && (run.closed || checksOnly) ? "evidence" : selectedTab;
  const { act, taken } = useRunActions(project, run, onStarted);
  const [confirm, setConfirm] = useState<"drop" | "take" | null>(null);
  const [openFile, openFailed] = useOpenFile(project, run.id);
  const can = actions(run);
  const ran = runModel(run);
  const params = { repo: project.root, run_id: run.id };
  const working = run.status === "running" && !run.interrupted;

  const diff = useQuery({
    queryKey: ["diff", project.root, run.id, run.phase, run.rounds, run.status],
    queryFn: () => call("runs.diff", params),
    enabled: tab === "changes" && run.closed === null,
  });

  const bundle = run.bundle;
  const findings = bundle ? [...bundle.criteria, ...bundle.checks] : [];
  const changed = bundle?.changed_files.length ?? (run.files.length || undefined);
  const earlier = run.exchanges.slice(0, -1);
  const latest = run.exchanges.at(-1);

  const main = (
    <div className="sheet flex flex-col gap-9">
      <header className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-faint">
          <Status tone={run.closed ? "neutral" : statusTone(run)}>{statusLabel(run)}</Status>
          {run.agent && (
            <span>
              {ran.provider} {ran.name}
              {ran.effort ? `, ${ran.effort}` : ""}
            </span>
          )}
          <span>Run #{run.id}</span>
        </div>
        <From run={run} onOpen={onStarted} />
        <h1 data-carried className="display selectable line-clamp-3 w-fit text-[clamp(20px,3cqw,27px)]">
          {run.intent ?? `Run ${run.id}`}
        </h1>
      </header>
      {earlier.length > 0 && (
        <Fold title="Earlier in this conversation" count={earlier.length}>
          <div className="flex flex-col gap-6">
            {earlier.map((x, i) => (
              <article key={i} className="flex flex-col gap-3">
                {i > 0 && <h2 className="selectable border-t border-line pt-5 whitespace-pre-wrap text-muted">{x.question}</h2>}
                {x.answer && <Said project={project} run={run} text={x.answer} />}
              </article>
            ))}
          </div>
        </Fold>
      )}
      {earlier.length > 0 && latest && (
        <h2 className="selectable text-[15px] leading-relaxed whitespace-pre-wrap text-muted">{latest.question}</h2>
      )}
      {checksOnly || (bare && run.phase === "execute")
        ? working && <Busy run={run} />
        : run.status !== "no_change" && !(bare && !working) && <Trace run={run} />}
      {working && <SoFar run={run} />}

      <div className="flex flex-col gap-3 empty:hidden">
        <ErrorNote error={act.error} />
        {run.failure && (
          <FailureNote failure={run.failure} note={run.note} onRetry={() => act.mutate("retry")} busy={act.isPending} />
        )}
        {run.failure?.kind === "untrusted" && <TrustReview root={run.repo} />}
        {run.status === "over_budget" && !run.closed && <OverBudget run={run} act={act} can={can.extend} />}
        {run.note && !run.failure && run.status !== "over_budget" && <Callout>{run.note}</Callout>}
        {run.interrupted && !run.closed && (
          <Callout title="Interrupted">
            {run.session && (run.phase === "execute" || run.phase === "fix")
              ? "No process is driving this run. Resume goes on in the agent's session, where it stopped; "
              : `No process is driving this run. Resume continues from the last checkpoint (${run.phase}); `}
            Drop deletes its worktree and branch.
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

      {run.message && !working && (
        <section aria-label="What the agent says">
          <Said project={project} run={run} text={run.message} />
        </section>
      )}

      {!working && <Activity run={run} />}

      {run.status !== "no_change" && (
      <div className="flex flex-col gap-7">
        {!checksOnly && <Segmented
          look="tabs"
          label="Section"
          value={tab}
          onChange={setTab}
          options={[
            { value: "evidence", label: "Evidence" },
            { value: "changes", label: "Changes", count: changed, disabled: run.closed !== null },
          ]}
        />}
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
                  ? checksOnly
                    ? "The checks are running."
                    : "Checks run as soon as the agent finishes its turn."
                  : can.check
                    ? "Nothing checked this change. Run checks shows what your tests, linter, and type checker say."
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
              <>
                {openFailed}
                <DiffView text={diff.data.text} truncated={diff.data.truncated} open={openFile} />
              </>
            ))}
        </div>
      </div>
      )}

      {confirm && (
        <Modal
          title={confirm === "drop" ? "Drop this run?" : "Apply changes?"}
          className="confirmation"
          onClose={() => setConfirm(null)}
        >
          <div className="flex flex-col gap-3 overflow-auto px-6 pb-6">
            <p className="leading-relaxed text-muted">
              {confirm === "take" && run.status === "refuted" && (
                <strong className="mb-2 block font-semibold text-refuted">Some of your checks fail with this change.</strong>
              )}
              {confirm === "take" && run.status === "changed" && (
                <strong className="mb-2 block font-semibold text-ink">No check ran on this change.</strong>
              )}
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
  const talks = !working && (can.reply || can.goOn);
  const footer = (can.cancel || can.resume || can.take || can.drop || talks) && (
    <div role="group" aria-label="Decision" className="rise flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-t border-line bg-surface px-[clamp(18px,3vw,40px)] py-3">
      {talks && (
        <div className="flex w-full flex-wrap items-end gap-x-3 gap-y-2">
          <FollowUp project={project} run={run} act={act} onStarted={onStarted} onTask={onTask} />
        </div>
      )}
      {(can.cancel || can.resume || can.take || can.drop) && (
      <>
      <p className="min-w-40 flex-1 text-[13px] leading-snug text-muted" role={act.isPending ? "status" : undefined}>
        {act.isPending
          ? "Updating run…"
          : can.take
            ? (run.report?.summary ??
              (run.status === "changed"
                ? "Nothing checked this change yet."
                : run.status === "verified"
                ? "Checks passed. Review the changes before applying them to your checkout."
                : "Verification is incomplete or some checks failed. Review the evidence before applying the changes."))
            : can.cancel
              ? checksOnly
                ? "The checks run on your files as they are."
                : "The agent edits its own copy. Your checkout stays as it is."
              : can.resume
                ? "Nothing is lost: the run stopped at a checkpoint."
                : run.bundle?.changed_files.length
                  ? "The run did not finish. Its changes stay in its own copy."
                  : "This run left nothing to take."}
      </p>
      <div className="flex flex-wrap gap-2">
        {can.drop && (
          <Button variant="ghost" onClick={() => setConfirm("drop")} disabled={act.isPending}>
            Drop run
          </Button>
        )}
        {can.check && (
          <Button onClick={() => act.mutate("check")} disabled={act.isPending}>
            Run checks
          </Button>
        )}
        {can.fix && (
          <Button onClick={() => act.mutate({ reply: null })} disabled={act.isPending} title="One more agent turn, with what the checks found">
            Have it fixed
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
      </>
      )}
    </div>
  );

  const inspector = <RunDetails project={project} run={run} />;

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
  const working = run.status === "running" && !run.interrupted;
  const good = run.status === "verified" && run.closed !== "dropped";
  return (
    <div className="relative">
      {width > 0 && (
        <Dog
          height={working ? 44 : 30}
          reach={reach}
          at={0}
          mood={work ? work.mood : good ? "glad" : "still"}
          bone={good}
          className="relative z-10 translate-y-px"
        />
      )}
      {work && width > 0 && <Working key={active} says={work.says} doing={run.live?.doing ?? null} reach={reach} width={width} since={run.since} />}
      <ol ref={track} aria-label="Run phases" className="grid auto-cols-fr grid-flow-col border-t border-line-strong">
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
