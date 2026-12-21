import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import type { CompileResult, Project } from "../core/protocol";
import { type AgentName, installedAgents } from "../core/runs";
import { Button, Dot, Empty, ErrorNote, Section } from "../ui/kit";
import { keys, useDoctor } from "./core";
import { SpecView } from "./SpecView";

export function Composer({
  project,
  onStarted,
}: {
  project: Project;
  onStarted: (runId: number) => void;
}) {
  const client = useQueryClient();
  const doctor = useDoctor(project.root);
  const agents = installedAgents(doctor.data ?? []);

  const [request, setRequest] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [compiled, setCompiled] = useState<CompileResult | null>(null);
  const [agent, setAgent] = useState<AgentName | null>(null);
  const [review, setReview] = useState(true);
  const chosen = agent && agents.includes(agent) ? agent : (agents[0] ?? null);

  const compile = useMutation({
    mutationFn: (withAnswers: Record<string, string>) =>
      call("compile", { repo: project.root, request: request.trim(), answers: withAnswers }),
    onSuccess: setCompiled,
  });
  const start = useMutation({
    mutationFn: () =>
      call("runs.start", {
        repo: project.root,
        compile_id: compiled!.compile_id,
        agent: chosen!,
        review,
      }),
    onSuccess: ({ run_id }) => {
      void client.invalidateQueries({ queryKey: keys.runs(project.root) });
      onStarted(run_id);
    },
  });

  // A spec describes the request it was compiled from; editing the request makes it stale.
  const stale = compiled !== null && compiled.spec.raw !== request.trim();
  const canCompile = request.trim().length > 0 && !compile.isPending;
  const canStart =
    compiled !== null && compiled.ready && !stale && chosen !== null && !start.isPending;

  const answer = (question: string, value: string) => {
    const next = { ...answers, [question]: value };
    setAnswers(next);
    compile.mutate(next);
  };

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col gap-4 overflow-y-auto px-8 pb-8">
        <header className="flex flex-col gap-1">
          <h1 className="text-[20px] font-semibold tracking-tight">New task</h1>
          <p className="text-muted">
            in <span className="font-medium text-ink">{project.name}</span>
            {project.branch && (
              <>
                {" "}
                on <span className="font-mono text-[12px]">{project.branch}</span>
              </>
            )}
          </p>
        </header>

        <div className="flex flex-col rounded-lg border border-line-strong bg-raised focus-within:border-accent/60">
          <textarea
            autoFocus
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && e.metaKey && canCompile) {
                e.preventDefault();
                setAnswers({});
                compile.mutate({});
              }
            }}
            placeholder="What should change? e.g. “Discounts over 100% must be rejected with a clear error.”"
            rows={5}
            className="resize-none bg-transparent px-3.5 py-3 text-[14px] leading-relaxed outline-none placeholder:text-faint"
          />
          <div className="flex items-center gap-2 border-t border-line px-2.5 py-2">
            <span className="text-2xs text-faint">
              Compiled offline from the repository. No model call.
            </span>
            <Button
              className="ml-auto"
              variant={compiled && !stale ? "secondary" : "primary"}
              disabled={!canCompile}
              shortcut="⌘↵"
              onClick={() => {
                setAnswers({});
                compile.mutate({});
              }}
            >
              {compile.isPending ? "Compiling…" : compiled ? "Recompile" : "Compile"}
            </Button>
          </div>
        </div>
        <ErrorNote error={compile.error} />

        {compiled && (
          <div className={stale ? "opacity-55 transition-opacity" : "transition-opacity"}>
            <SpecView result={compiled} answers={answers} onAnswer={answer} />
          </div>
        )}
      </div>

      <aside className="flex w-72 shrink-0 flex-col gap-6 overflow-y-auto border-l border-line bg-canvas/50 px-5 pb-6">
        <Section title="Run">
          <div className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5">
              <span className="text-[12px] text-muted">Agent</span>
              <div className="flex gap-1 rounded-md bg-sunken p-0.5">
                {(["claude", "codex"] as const).map((a) => (
                  <button
                    key={a}
                    type="button"
                    disabled={!agents.includes(a)}
                    onClick={() => setAgent(a)}
                    className={`h-6 flex-1 rounded text-[12px] font-medium disabled:opacity-35 ${
                      chosen === a ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"
                    }`}
                    title={agents.includes(a) ? undefined : `${a} CLI not found on PATH`}
                  >
                    {a === "claude" ? "Claude Code" : "Codex"}
                  </button>
                ))}
              </div>
            </label>
            <label className="flex items-center gap-2 text-[12.5px] text-muted">
              <input
                type="checkbox"
                checked={review}
                onChange={(e) => setReview(e.target.checked)}
                className="accent-[var(--accent)]"
              />
              Review the diff with the same agent
            </label>
            <Button
              variant="primary"
              disabled={!canStart}
              onClick={() => start.mutate()}
              className="justify-center"
            >
              {start.isPending ? "Starting…" : "Start run"}
            </Button>
            <p className="text-2xs leading-4 text-faint">
              {startHint(compiled, stale, chosen)} The agent uses your own CLI sign-in and quota.
            </p>
            <ErrorNote error={start.error} />
          </div>
        </Section>

        <Section title="Setup">
          {doctor.isPending && <Empty>Checking…</Empty>}
          <ErrorNote error={doctor.error} />
          <ul className="flex flex-col gap-2">
            {doctor.data?.map((f) => (
              <li key={f.name} className="flex gap-2">
                <span className="pt-1.5">
                  <Dot
                    tone={
                      f.level === "ok" ? "confirmed" : f.level === "warn" ? "inconclusive" : "refuted"
                    }
                  />
                </span>
                <div className="flex min-w-0 flex-col">
                  <span className="text-[12.5px] font-medium">{f.name}</span>
                  <span className="selectable text-2xs break-words text-faint">{f.detail}</span>
                  {f.fix && f.level !== "ok" && (
                    <code className="selectable mt-0.5 font-mono text-2xs break-words text-muted">
                      {f.fix}
                    </code>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Section>
      </aside>
    </div>
  );
}

function startHint(compiled: CompileResult | null, stale: boolean, agent: AgentName | null) {
  if (agent === null) return "Install Claude Code or Codex to run tasks.";
  if (compiled === null) return "Compile the task first.";
  if (stale) return "The request changed: recompile.";
  if (!compiled.ready) return "Answer the open questions and fix errors first.";
  return "Runs in a new git worktree; your checkout is not touched.";
}
