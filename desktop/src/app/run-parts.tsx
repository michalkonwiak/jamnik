// What the views of a run share: its actions, its details, and how work in progress looks.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { call } from "../core/client";
import { choiceLabel, runModel } from "../core/models";
import { tildify } from "../core/paths";
import type { Failure, Phase, Project, RunView } from "../core/protocol";
import { formatSeconds, formatTokens } from "../core/runs";
import { ROLE_LABEL } from "../core/usage";
import { type Mood, useWidth } from "../ui/Dog";
import { Button, Callout, Clause, Dog, ErrorNote, Mono } from "../ui/kit";
import { OutputText } from "../ui/Output";
import { keys } from "./core";
import { Spend } from "./Spend";

type RunAction = "cancel" | "resume" | "take" | "drop" | "retry" | { reply: string | null };

export function useRunActions(project: Project, run: RunView, onStarted: (id: number) => void) {
  const client = useQueryClient();
  const params = { repo: project.root, run_id: run.id };
  const [taken, setTaken] = useState<string[] | null>(null);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.openRuns });
    return client.invalidateQueries({ queryKey: keys.runs(project.root) });
  };

  const act = useMutation({
    mutationFn: async (action: RunAction) => {
      if (typeof action === "object") {
        await call("runs.reply", { ...params, text: action.reply });
        return;
      }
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
  return { act, taken };
}

type Act = ReturnType<typeof useRunActions>["act"];

/** What the dog does in a phase, and what it says at the start, after a minute, and after five. */
export type AtWork = { mood: Mood; says: [string, string, string] };

export const AT_WORK: Partial<Record<Phase, AtWork>> = {
  execute: { mood: "digging", says: ["Working, digging in…", "Still digging…", "This one is buried deep…"] },
  verify: { mood: "sniffing", says: ["Sniffing out what broke…", "Still sniffing…", "Checking every corner…"] },
  fix: { mood: "digging", says: ["Digging again…", "Still digging…", "This one is buried deep…"] },
  review: { mood: "sniffing", says: ["A second nose is on it…", "Still sniffing…", "Reading every line…"] },
  finish: { mood: "walking", says: ["Bringing it back…", "Bringing it back…", "Bringing it back…"] },
};

/** Stands in front of the dog, or above its back once that is where the room is. */
export function Working({
  says,
  doing,
  reach,
  width,
}: {
  says: AtWork["says"];
  doing: string | null;
  reach: number;
  width: number;
}) {
  const [age, setAge] = useState(0);
  useEffect(() => {
    const timers = [setTimeout(() => setAge(1), 60_000), setTimeout(() => setAge(2), 300_000)];
    return () => timers.forEach(clearTimeout);
  }, []);
  const ahead = reach < width / 2;
  return (
    <span
      className="absolute max-w-[60%] truncate text-[12.5px] text-muted"
      style={ahead ? { top: 14, left: Math.max(reach, 88) + 36 } : { top: -2, left: 18 }}
    >
      {says[age]}
      {doing && <Mono className="ml-3 text-faint">{doing}</Mono>}
    </span>
  );
}

/** Work without phases: the dog on a line, and what the agent does right now. */
export function Busy({ run }: { run: RunView }) {
  const [track, width] = useWidth<HTMLDivElement>();
  // Longer with every model call, so the wait shows that it moves.
  const steps = run.live?.requests ?? 0;
  const reach = width * Math.min(0.55, 0.12 + steps * 0.05);
  const says: AtWork["says"] = run.agent
    ? ["Sniffing around…", "Still sniffing…", "Reading every corner…"]
    : AT_WORK.verify!.says;
  return (
    <div ref={track} role="status" className="relative border-b border-line-strong">
      {width > 0 && (
        <>
          <Dog height={36} reach={reach} at={0} mood="sniffing" className="translate-y-px" />
          <Working says={says} doing={run.live?.doing ?? null} reach={reach} width={width * 1.2} />
        </>
      )}
    </div>
  );
}

/** JAMNIK stopped the run, not the provider, and the session can go on. */
export function OverBudget({ run, act, can }: { run: RunView; act: Act; can: boolean }) {
  return (
    <Callout
      title="Stopped at this run's budget"
      actions={
        can && (
          <Button variant="primary" disabled={act.isPending} onClick={() => act.mutate({ reply: null })}>
            Continue with the same budget again
          </Button>
        )
      }
    >
      It processed {formatTokens(run.tokens - run.budgeted_tokens)} tokens; JAMNIK allows it {formatTokens(run.limits.max_tokens)}. This is
      JAMNIK's own stop, not your plan's limit. Continuing keeps what the agent has read.
    </Callout>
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

export function FailureNote({
  failure,
  note,
  onRetry,
  busy,
  retry = "Retry with the same spec",
}: {
  failure: Failure;
  note: string | null;
  onRetry: () => void;
  busy: boolean;
  retry?: string;
}) {
  return (
    <Callout
      tone="refuted"
      title={FAILURE_TITLE[failure.kind]}
      actions={
        <Button onClick={onRetry} disabled={busy}>
          {retry}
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

/** What a run used and where it is, beside its result. */
export function RunDetails({ project, run }: { project: Project; run: RunView }) {
  const ran = runModel(run);
  const isolated = run.branch !== "";
  return (
    <div className="flex h-full flex-col gap-8 overflow-y-auto p-5">
      <Spend run={run} />
      <Calls project={project} run={run} />
      <Clause title="Details">
        <dl className="flex flex-col gap-3 text-[12.5px]">
          {run.agent && <Field
            label={ran.confirmed ? "Model, as the CLI reported it" : "Model requested"}
            value={[ran.name, ran.effort].filter(Boolean).join(", ")}
          />}
          <Field label="Agent time" value={formatSeconds(run.agent_seconds)} />
          {isolated && <Field label="Fix rounds" value={`${run.rounds} of ${run.limits.max_rounds}`} />}
          {run.agent && !ran.confirmed && run.status !== "running" && (
            <p className="-mt-2 text-[12px] leading-relaxed text-faint">
              {ran.provider} did not report which model answered.
            </p>
          )}
          {isolated && run.reviewer && <Field label="Reviewer" value={choiceLabel(run.reviewer)} />}
          {isolated && !run.closed && <Field label="Branch" value={run.branch} mono />}
          {!run.closed && <Field label={isolated ? "Worktree" : "Read in place"} value={tildify(run.worktree)} mono />}
          {isolated && <Field label="Base" value={run.base.slice(0, 12)} mono />}
          {run.commit && <Field label="Commit" value={run.commit.slice(0, 12)} mono />}
          <Field label="Spec" value={`compile #${run.compile_id}`} mono />
        </dl>
      </Clause>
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

/** Every turn of this task, JAMNIK's own included. */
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
    <Clause title="Agent turns">
    <ul aria-label="Agent turns" className="flex flex-col gap-3 text-[12.5px]">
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
