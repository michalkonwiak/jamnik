import { useEffect, useRef, useState } from "react";
import { followUp, modeInfo } from "../core/modes";
import { runModel } from "../core/models";
import type { Choice, RunView } from "../core/protocol";
import { actions, statusLabel, statusTone } from "../core/runs";
import { CopyButton } from "../ui/CopyButton";
import { Button, Callout, ErrorNote, Status } from "../ui/kit";
import { FollowUp } from "./FollowUp";
import { Said } from "./OpenFile";
import { Workspace } from "./layout";
import type { RunProps } from "./RunPanel";
import { Activity, Busy, FailureNote, From, OverBudget, RunDetails, SoFar, useRunActions } from "./run-parts";
import { TrustReview } from "./TrustPanel";

/** A question and its answer. The answer is the page; how it was made stays beside it. */
export function AnswerPanel({
  project,
  run,
  wide,
  inspectorOpen,
  onCloseInspector,
  onStarted,
  onTask,
}: RunProps & { run: RunView }) {
  const { act } = useRunActions(project, run, onStarted);
  const can = actions(run);
  const ran = runModel(run);
  const working = run.status === "running" && !run.interrupted;
  const latest = useRef<HTMLElement>(null);
  const count = run.exchanges.length;
  const [first] = useState(count);
  // A follow-up comes into view; opening an old answer starts at its top.
  useEffect(() => {
    if (count > first) latest.current?.scrollIntoView({ block: "start" });
  }, [count, first]);

  const last = run.exchanges.at(-1);
  // Nothing starts here: the composer shows the plan of the change first.
  const carryOut = () =>
    onTask(followUp(run.mode), "implement", {
      run: run.id,
      agent: { provider: run.agent, model: run.model, effort: run.effort } as Choice,
      carry: true,
    });

  const main = (
    <div className="sheet flex flex-col gap-10">
      {run.exchanges.map((x, i) => (
        <article key={i} ref={i === count - 1 ? latest : undefined} className="flex scroll-mt-6 flex-col gap-5">
          <header className="flex flex-col gap-2">
            {i === 0 && (
              <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-faint">
                <Status tone={statusTone(run)}>{statusLabel(run)}</Status>
                <span>{modeInfo(run.mode).label}</span>
                <span>
                  {ran.provider} {ran.name}
                </span>
                <span>Run #{run.id}</span>
              </div>
            )}
            {i === 0 && <From run={run} onOpen={onStarted} />}
            {i === 0 ? (
              <h1 data-carried className="selectable w-fit text-[15px] leading-relaxed whitespace-pre-wrap text-muted">
                {x.question}
              </h1>
            ) : (
              <h2 className="selectable border-t border-line pt-6 text-[15px] leading-relaxed whitespace-pre-wrap text-muted">
                {x.question}
              </h2>
            )}
          </header>
          {x.answer && <Said project={project} run={run} text={x.answer} />}
          {i === count - 1 && working && (
            <>
              <Busy run={run} />
              <SoFar run={run} />
            </>
          )}
        </article>
      ))}
      {!working && <Activity run={run} />}
      <div className="flex flex-col gap-3 empty:hidden">
        <ErrorNote error={act.error} />
        {run.failure && (
          <FailureNote
            failure={run.failure}
            note={run.note}
            retry="Ask again"
            onRetry={() => act.mutate("retry")}
            busy={act.isPending}
          />
        )}
        {run.failure?.kind === "untrusted" && <TrustReview root={run.repo} />}
        {run.status === "over_budget" && <OverBudget run={run} act={act} can={can.extend} />}
        {run.note && !run.failure && run.status !== "over_budget" && <Callout>{run.note}</Callout>}
        {run.interrupted && (
          <Callout
            title="Interrupted"
            actions={<Button onClick={() => act.mutate("resume")}>{run.session ? "Continue" : "Ask again"}</Button>}
          >
            {run.session
              ? "Nothing answers this question any more. Continuing goes on in the agent's session, where it stopped."
              : "Nothing answers this question any more. Asking again starts the turn over."}
          </Callout>
        )}
      </div>
    </div>
  );

  const footer = (working || can.reply) && (
    <div
      role="group"
      aria-label={working ? "Working" : "Follow up"}
      className="rise flex shrink-0 flex-wrap items-end gap-x-3 gap-y-2 border-t border-line bg-surface px-[clamp(18px,3vw,40px)] py-3"
    >
      {working ? (
        <>
          <p className="min-w-40 flex-1 self-center text-[13px] text-muted">
            {run.tree?.kind === "commit"
              ? "The agent reads a copy of another commit. It cannot edit it."
              : "The agent reads your project as it is now. It cannot edit it."}
          </p>
          <Button variant="danger" onClick={() => act.mutate("cancel")} disabled={act.isPending}>
            Stop
          </Button>
        </>
      ) : (
        <FollowUp project={project} run={run} act={act} onStarted={onStarted} onTask={onTask}>
          {last?.answer && (
            <>
              <CopyButton text={last.answer} label="Copy answer" />
              <Button className="!h-9" onClick={carryOut}>
                {run.mode === "plan" ? "Carry out this plan" : "Make these changes"}
              </Button>
            </>
          )}
        </FollowUp>
      )}
    </div>
  );

  return (
    <Workspace
      main={main}
      footer={footer}
      inspector={
        <RunDetails
          project={project}
          run={run}
          onTidy={can.tidy ? () => act.mutate("drop") : undefined}
        />
      }
      wide={wide}
      open={inspectorOpen}
      onClose={onCloseInspector}
    />
  );
}
