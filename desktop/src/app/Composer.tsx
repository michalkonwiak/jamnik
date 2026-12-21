import { LockKeyhole, ChevronRight } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { call } from "../core/client";
import type { CompileResult, DoctorFinding, Project } from "../core/protocol";
import { type AgentName, installedAgents } from "../core/runs";
import { Button, Clause, Dot, Empty, ErrorNote, Inline, Segmented, Switch } from "../ui/kit";
import { keys, useDoctor } from "./core";
import { Workspace } from "./layout";
import { SpecView } from "./SpecView";
import { TrustReview, TrustStatus, useTrust } from "./TrustPanel";

export function Composer({
  project,
  wide,
  inspectorOpen,
  onCloseInspector,
  onOpenInspector,
  onStarted,
}: {
  project: Project;
  wide: boolean;
  inspectorOpen: boolean;
  onCloseInspector: () => void;
  onOpenInspector: () => void;
  onStarted: (runId: number) => void;
}) {
  const client = useQueryClient();
  const doctor = useDoctor(project.root);
  const agents = installedAgents(doctor.data ?? []);
  const trust = useTrust(project.root);
  const trusted = trust.data?.level === "trusted";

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
    mutationFn: (compileId: number) =>
      call("runs.start", { repo: project.root, compile_id: compileId, agent: chosen!, review }),
    onSuccess: ({ run_id }) => {
      void client.invalidateQueries({ queryKey: keys.runs(project.root) });
      onStarted(run_id);
    },
  });

  // A spec describes the request it was compiled from; editing the request makes it stale.
  const stale = compiled !== null && compiled.spec.raw !== request.trim();
  const canCompile = request.trim().length > 0 && !compile.isPending;
  const canStart =
    compiled !== null && compiled.ready && !stale && chosen !== null && trusted && !start.isPending;

  const runCompile = () => {
    setAnswers({});
    compile.mutate({});
  };
  const runStart = () => {
    if (canStart) start.mutate(compiled.compile_id);
  };
  const answer = (question: string, value: string) => {
    const next = { ...answers, [question]: value };
    setAnswers(next);
    compile.mutate(next);
  };

  const main = (
    <div className="composer mx-auto flex max-w-[860px] flex-col gap-5 px-10 pt-10 pb-16">
      <div className="flex flex-col gap-5">
        <h1 className="display text-[clamp(28px,4.6cqw,40px)]">What should change?</h1>
        <div className="editor group flex flex-col rounded-[12px] border border-line-strong bg-raised shadow-[0_1px_2px_rgb(0_0_0/0.04)] transition-colors focus-within:border-accent/70">
          <textarea
            autoFocus
            aria-label="Task request"
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || !e.metaKey) return;
              e.preventDefault();
              if (e.shiftKey) runStart();
              else if (canCompile) runCompile();
            }}
            placeholder="Describe the change, constraints, and expected result…"
            rows={4}
            className="field-sizing-content max-h-[40vh] min-h-[clamp(116px,19vh,220px)] resize-none bg-transparent px-4 pt-3.5 pb-2 text-[16px] leading-relaxed outline-none placeholder:text-faint"
          />
          <div className="flex items-center gap-3 px-3 pb-3">
            <span className="flex items-center gap-2 text-xs text-faint">
              <LockKeyhole size={13} /> Compiles locally
            </span>
            <Button
              className="ml-auto"
              variant={compiled && !stale ? "secondary" : "primary"}
              disabled={!canCompile}
              shortcut="⌘↵"
              onClick={runCompile}
            >
              {compile.isPending ? "Compiling…" : compiled ? "Recompile" : "Compile"}
            </Button>
          </div>
        </div>
        <ErrorNote error={compile.error} />
      </div>

      {compiled ? (
        <div key={compiled.compile_id} className="rise" aria-busy={compile.isPending}>
          {stale && (
            <p className="mb-4 font-mono text-[11px] text-running">
              The request changed since this spec was compiled. Recompile with ⌘↵.
            </p>
          )}
          {!inspectorOpen && (
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
              <span className="text-xs text-muted">Review agent settings and repository trust.</span>
              <Button onClick={onOpenInspector}>Run settings</Button>
            </div>
          )}
          <div className={stale ? "opacity-70" : ""}>
            <SpecView result={compiled} answers={answers} onAnswer={answer} />
          </div>
        </div>
      ) : (
        <Hints onUse={!request.trim() ? setRequest : undefined} />
      )}
    </div>
  );

  const inspector = (
    <div className="flex flex-col gap-7 p-5">
      <section className="flex flex-col gap-4">
        <div className="eyebrow">Run</div>
        <div className="flex flex-col gap-2">
          <span className="text-[12px] text-muted">Agent</span>
          <Segmented
            label="Agent"
            value={chosen}
            onChange={setAgent}
            options={(["claude", "codex"] as const).map((a) => ({
              value: a,
              label: a === "claude" ? "Claude Code" : "Codex",
              disabled: !agents.includes(a),
              title: agents.includes(a) ? undefined : `${a} CLI not found on PATH`,
            }))}
          />
        </div>
        <Switch checked={review} onChange={setReview} label="Review the diff afterwards" />
        <TrustReview root={project.root} />
        <Button variant="primary" size="lg" disabled={!canStart} onClick={runStart} shortcut="⌘⇧↵">
          {start.isPending ? "Starting…" : "Start run"}
        </Button>
        <p className="text-[11.5px] leading-relaxed text-faint">
          {startHint(compiled, stale, chosen, doctor.isPending, trusted)}
        </p>
        <ErrorNote error={start.error} />
      </section>

      <TrustStatus root={project.root} />

      <Clause title="Readiness" aside={doctor.data ? summary(doctor.data) : undefined}>
        {doctor.isPending && <Empty>Checking this repository…</Empty>}
        <ErrorNote error={doctor.error} />
        <ul className="flex flex-col gap-3">
          {doctor.data?.map((f) => (
            <Finding key={f.name} finding={f} />
          ))}
        </ul>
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

function Hints({ onUse }: { onUse?: (example: string) => void }) {
  const example = "Reject discounts over 100% in cart.py with a clear error. Keep the public API unchanged.";
  return (
    <details className="group text-[13px] text-muted">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 hover:text-ink">
        <ChevronRight className="transition-transform group-open:rotate-90" size={14} />
        Example task
      </summary>
      <p className="selectable mt-3 max-w-[55ch] border-l-2 border-line pl-4 leading-relaxed">{example}</p>
      {onUse && (
        <Button variant="ghost" className="mt-2" onClick={() => onUse(example)}>
          Use example
        </Button>
      )}
    </details>
  );
}

function Finding({ finding: f }: { finding: DoctorFinding }) {
  const tone = f.level === "ok" ? "confirmed" : f.level === "warn" ? "inconclusive" : "refuted";
  return (
    <li className="flex gap-2.5">
      <span className="pt-[6px]">
        <Dot tone={tone} />
      </span>
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[12.5px] font-medium">{f.name}</span>
        <span className="selectable text-[11.5px] leading-snug break-words text-faint">
          <Inline text={f.detail} />
        </span>
        {f.fix && f.level !== "ok" && (
          <code className="selectable mt-1 rounded-[5px] bg-sunken px-1.5 py-1 font-mono text-[10.5px] break-words text-muted">
            {f.fix}
          </code>
        )}
      </div>
    </li>
  );
}

function summary(findings: DoctorFinding[]): string {
  const bad = findings.filter((f) => f.level !== "ok").length;
  return bad === 0 ? "all clear" : `${bad} to look at`;
}

function startHint(
  compiled: CompileResult | null,
  stale: boolean,
  agent: AgentName | null,
  checking: boolean,
  trusted: boolean,
) {
  if (agent === null)
    return checking ? "Looking for agent CLIs…" : "Install Claude Code or Codex and sign in to run tasks.";
  if (compiled === null) return "Compile a task to enable the run. Runs use your agent account and quota.";
  if (stale) return "The request changed. Recompile before starting.";
  if (!compiled.ready) return "Answer the open questions and resolve errors first.";
  if (!trusted) return "Trust the repository first: a run executes its checks and agent configuration.";
  return "The agent works in a new git worktree. Your checkout stays untouched until you take the change.";
}
