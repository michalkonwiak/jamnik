// What the views of a run share: its actions, its details, and how work in progress looks.
import { TerminalHere } from "./Terminals";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { call } from "../core/client";
import { choiceLabel, runModel } from "../core/models";
import { tildify } from "../core/paths";
import { codeText, named, tokensText } from "../core/limits";
import type { Failure, Mode, Phase, Project, RunView, Source } from "../core/protocol";
import { formatSeconds, formatTokens } from "../core/runs";
import { ROLE_LABEL } from "../core/usage";
import { type Mood, useWidth } from "../ui/Dog";
import { Button, Callout, Clause, Dog, ErrorNote, Fold, Glyph, Mono, Quiet } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { OutputText } from "../ui/Output";
import { keys } from "./core";
import { Amount, LEAST_CONTEXT } from "./Limits";
import { Spend } from "./Spend";

type RunAction = "cancel" | "resume" | "take" | "drop" | "retry" | "check" | { reply: string | null; mode?: Mode; images?: string[]; max_tokens?: number; max_context?: number };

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
        const { reply, ...rest } = action;
        await call("runs.reply", { ...params, text: reply, ...rest });
        return;
      }
      switch (action) {
        case "cancel":
          await call("runs.cancel", params);
          return;
        case "resume":
          await call("runs.resume", params);
          return;
        case "check":
          await call("runs.check", params);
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
            max_context: run.limits.max_context,
            ref: run.tree?.kind === "commit" ? (run.tree.ref ?? run.tree.commit) : null,
            basis_run: run.basis?.run_id,
            carry: !!run.basis?.session,
            help: run.help,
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
  since,
}: {
  says: AtWork["says"];
  since: number | null;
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
      <Elapsed since={since} />
      {doing && <Mono className="ml-3 text-faint">{doing}</Mono>}
    </span>
  );
}

/** How long the work has been going on, second by second. */
function Elapsed({ since }: { since: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  if (since === null) return null;
  return (
    <span aria-hidden className="ml-3 tabular-nums">
      {formatSeconds(Math.max(0, now / 1000 - since))}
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
          <Working says={says} doing={run.live?.doing ?? null} reach={reach} width={width * 1.2} since={run.since} />
        </>
      )}
    </div>
  );
}

/** The way back to the run whose conversation this one goes on from. */
export function From({ run, onOpen }: { run: RunView; onOpen: (runId: number) => void }) {
  if (!run.basis) return null;
  const { run_id, question } = run.basis;
  return (
    <button
      type="button"
      onClick={() => onOpen(run_id)}
      className="flex max-w-full items-center gap-2 self-start text-[12.5px] text-muted hover:text-ink"
    >
      <Glyph name="back" size={8} className="shrink-0" />
      <span className="truncate">
        Goes on from run #{run_id}
        {question && `: ${question}`}
      </span>
    </button>
  );
}

/** What the agent has said and done in the turn so far, as far as its CLI tells. */
export function SoFar({ run }: { run: RunView }) {
  const says = run.live?.says.trim();
  if (!says && !run.live?.actions.length) return null;
  return (
    <div className="flex flex-col gap-5">
      {says && (
        <div aria-label="The agent's latest message" className="text-muted">
          <Markdown text={says} />
        </div>
      )}
      <Activity run={run} />
    </div>
  );
}

const size = (s: Source) => (s.images ? "image" : `about ${formatTokens(Math.max(1, Math.round(s.chars / 4)))}`);

/** Every command and file the agent used, with the size of what came back. */
export function Activity({ run }: { run: RunView }) {
  const did = [...run.actions, ...(run.live?.actions ?? [])];
  if (!did.length) return null;
  return (
    <Fold title="What the agent did" count={did.length}>
      <ol className="flex max-h-96 flex-col gap-1 overflow-y-auto text-[12.5px]">
        {did.map((s, i) => (
          <li key={i} className="flex items-baseline gap-3">
            <Glyph
              name={s.failed ? "cross" : "dot"}
              size={9}
              className={`shrink-0 self-center ${s.failed ? "text-refuted" : "text-faint"}`}
            />
            <Mono className="selectable min-w-0 flex-1 truncate">{s.label}</Mono>
            <span className="shrink-0 text-[12px] text-faint">{s.failed ? `failed, ${size(s)}` : size(s)}</span>
          </li>
        ))}
      </ol>
      <p className="text-[12px] text-faint">Sizes are what came back, in tokens, worked out from the text.</p>
    </Fold>
  );
}

/** JAMNIK stopped the run, not the provider, and the session can go on with what the user allows. */
export function OverBudget({ run, act, can }: { run: RunView; act: Act; can: boolean }) {
  const byContext = run.stopped_by === "context";
  const before = (byContext ? run.limits.max_context : run.limits.max_tokens) ?? 0;
  const [allowed, setAllowed] = useState<number | null>(byContext ? before * 2 : before);
  return (
    <Callout
      title={byContext ? "Stopped at this run's conversation limit" : "Stopped at this run's budget"}
      actions={
        can && (
          <div className="flex flex-wrap items-end gap-3">
            <Amount
              label={byContext ? "Largest conversation" : "Tokens it may add"}
              value={allowed}
              placeholder={tokensText(before)}
              least={byContext ? Math.max(LEAST_CONTEXT, before + 1) : undefined}
              onChange={setAllowed}
            />
            <Button
              variant="primary"
              className="!h-9"
              disabled={act.isPending || allowed === null}
              onClick={() =>
                act.mutate({ reply: null, ...(byContext ? { max_context: allowed! } : { max_tokens: allowed! }) })
              }
            >
              Continue
            </Button>
          </div>
        )
      }
    >
      {byContext
        ? `Its conversation reached ${formatTokens(before)} tokens, the largest this run may have. `
        : `It processed ${formatTokens(run.tokens - run.budgeted_tokens)} tokens; JAMNIK allows it ${formatTokens(run.limits.max_tokens)}. `}
      This is JAMNIK's own stop, not your plan's limit. Continuing keeps what the agent has read.
    </Callout>
  );
}

const FAILURE_TITLE: Record<Failure["kind"], string> = {
  limit: "The agent hit its usage limit",
  auth: "The agent CLI is not signed in",
  missing: "The agent CLI was not found",
  timeout: "The agent ran out of time",
  unprotected: "JAMNIK cannot keep this agent away from your secrets",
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
export function RunDetails({
  project,
  run,
  onTidy,
}: {
  project: Project;
  run: RunView;
  /** Removes the copy an answer was read from. */
  onTidy?: () => void;
}) {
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
          {run.agent && !ran.confirmed && run.status !== "running" && (
            <p className="-mt-2 text-[12px] leading-relaxed text-faint">
              {ran.provider} did not report which model answered.
            </p>
          )}
          <Field
            label="Agent time"
            value={run.live && run.status === "running" && !run.agent_seconds ? "Counted when the turn ends" : formatSeconds(run.agent_seconds)}
          />
          {isolated && <Field label="Fix rounds" value={`${run.rounds} of ${run.limits.max_rounds}`} />}
          {isolated && run.reviewer && <Field label="Reviewer" value={choiceLabel(run.reviewer)} />}
          {isolated && !run.closed && <Field label="Branch" value={run.branch} mono />}
          {!run.closed && <Field label={run.worktree !== run.repo ? "Worktree" : "Read in place"} value={tildify(run.worktree)} mono />}
          {!run.closed && run.worktree !== run.repo && <TerminalHere cwd={run.worktree} label={`Run #${run.id}`} />}
          {run.tree && <Field label="Code it worked on" value={codeText(run.tree, run.status !== "running")} />}
          {!!run.tree?.left_out.length && <Field label="Left out of the copy" value={named(run.tree.left_out)} />}
          {!!run.tree?.ignored.length && <Field label="Ignored by git, so not in the copy" value={named(run.tree.ignored)} />}
          {!!run.tree?.packages.length && <Field label="Installed packages copied along" value={named(run.tree.packages)} />}
          {run.basis && (
            <Field
              label={`Builds on run #${run.basis.run_id}`}
              value={
                (run.basis.session ? "Went on from its conversation." : "Started from its answer's text.") +
                (run.basis.changed.length ? ` Changed since: ${named(run.basis.changed)}.` : "")
              }
            />
          )}
          {run.reads && <Field label="What the agent could read" value={run.reads} />}
          {isolated && <Field label="Base" value={run.base.slice(0, 12)} mono />}
          {run.commit && <Field label="Commit" value={run.commit.slice(0, 12)} mono />}
          <Field label="Spec" value={`compile #${run.compile_id}`} mono />
        </dl>
        {onTidy && (
          <Quiet className="self-start" onClick={onTidy}>
            Remove this copy
          </Quiet>
        )}
      </Clause>
    </div>
  );
}

function Field({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-[12px] text-faint">{label}</dt>
      <dd className={`selectable leading-relaxed ${mono ? "font-mono text-[11px] break-all" : "wrap-anywhere"}`}>{value}</dd>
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
