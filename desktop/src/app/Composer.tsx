import {
  ChevronRight,
  ArrowUpRight,
  ArrowRight,
  LoaderCircle,
  SlidersHorizontal,
} from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PreferencesContext } from "./preferences";
import { useRef, useContext, useState } from "react";
import { call } from "../core/client";
import type { Choice, CompileResult, DoctorFinding, Project } from "../core/protocol";
import { blocked, choiceLabel } from "../core/models";
import { Button, Clause, Dot, Empty, ErrorNote, Inline, Switch } from "../ui/kit";
import { keys, useDoctor, useModelSettings, useProviders } from "./core";
import { ModelPicker } from "./ModelPicker";
import { useSaveChoice } from "./ModelSettings";
import { Workspace } from "./layout";
import { SpecView } from "./SpecView";
import { TrustReview, TrustStatus, useTrust } from "./TrustPanel";

export function Composer({
  onGuide,
  drafts,
  project,
  wide,
  inspectorOpen,
  onCloseInspector,
  onOpenInspector,
  onStarted,
}: {
  onGuide: () => void;
  drafts: Map<string, string>;
  project: Project;
  wide: boolean;
  inspectorOpen: boolean;
  onCloseInspector: () => void;
  onOpenInspector: () => void;
  onStarted: (runId: number) => void;
}) {
  const editor = useRef<HTMLTextAreaElement>(null);
  const client = useQueryClient();
  const doctor = useDoctor(project.root);
  const passed = doctor.data?.filter((f) => f.level === "ok") ?? [];
  const attention = doctor.data?.filter((f) => f.level !== "ok") ?? [];
  const providers = useProviders();
  const settings = useModelSettings(project.root);
  const save = useSaveChoice(project.root);
  const trust = useTrust(project.root);
  const trusted = trust.data?.level === "trusted";

  const prefs = useContext(PreferencesContext);
  const [request, setText] = useState(() => drafts.get(project.root) ?? "");
  function setRequest(text: string) {
    setText(text);
    if (text) drafts.set(project.root, text);
    else drafts.delete(project.root);
  }
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [compiled, setCompiled] = useState<CompileResult | null>(null);
  // A choice made here applies to this task only, until it is saved for the project.
  const [picked, setPicked] = useState<{ implement?: Choice; review?: Choice }>({});
  const [reviewOverride, setReview] = useState<boolean | null>(null);
  const review = reviewOverride ?? prefs.review;
  const agent = picked.implement ?? settings.data?.implement.choice ?? null;
  // Unless set on its own, the review follows the implementing model, this task's choice included.
  const ownReview = picked.review ?? (settings.data?.review.scope === "default" ? null : settings.data?.review.choice);
  const planner = settings.data?.compile.choice;
  const unavailable = agent && blocked(providers.data?.find((p) => p.name === agent.provider));
  const chosen = agent && !unavailable ? agent : null;

  const compile = useMutation({
    mutationFn: (withAnswers: Record<string, string>) =>
      call("compile", { repo: project.root, request: request.trim(), answers: withAnswers }),
    onSuccess: setCompiled,
  });
  const start = useMutation({
    mutationFn: (compileId: number) =>
      call("runs.start", {
        repo: project.root,
        compile_id: compileId,
        agent: chosen!.provider as "claude" | "codex",
        agent_model: chosen!.model,
        effort: chosen!.effort,
        reviewer: picked.review ?? null,
        review,
        max_rounds: prefs.rounds,
      }),
    onSuccess: ({ run_id }) => {
      if (drafts.get(project.root) === request) drafts.delete(project.root);
      void client.invalidateQueries({ queryKey: keys.runs(project.root) });
      onStarted(run_id);
    },
  });

  // A spec describes the request it was compiled from; editing the request makes it stale.
  const stale = compiled !== null && compiled.spec.raw !== request.trim();
  const canCompile = request.trim().length > 0 && !compile.isPending && !start.isPending;
  const canStart =
    compiled !== null &&
    compiled.ready &&
    !stale &&
    chosen !== null &&
    trusted &&
    !compile.isPending &&
    !start.isPending;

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
            ref={editor}
            readOnly={start.isPending}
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
            placeholder="Describe the outcome and anything to leave unchanged…"
            rows={4}
            className="field-sizing-content max-h-[40vh] min-h-[clamp(116px,19vh,220px)] resize-none bg-transparent px-4 pt-3.5 pb-2 text-[16px] leading-relaxed outline-none placeholder:text-faint"
          />
          <div className="flex items-center gap-3 px-2.5 pb-2.5">
            {agent && (
              <ModelPicker
                look="quiet"
                label="Agent for this task"
                value={agent}
                providers={providers.data}
                loading={providers.isFetching}
                disabled={start.isPending}
                onChange={(implement) => setPicked({ ...picked, implement })}
                footer={(close) =>
                  picked.implement && (
                    <SaveChoice
                      project={project.name}
                      onSave={(forProject) => {
                        save.mutate(
                          { role: "implement", choice: picked.implement!, project: forProject },
                          { onSuccess: () => setPicked({ ...picked, implement: undefined }) },
                        );
                        close();
                      }}
                    />
                  )
                }
              />
            )}
            <Button
              className="ml-auto"
              variant={compiled && !stale ? "secondary" : "primary"}
              disabled={!canCompile}
              shortcut="⌘↵"
              onClick={runCompile}
            >
              {compile.isPending && <LoaderCircle className="animate-spin" size={14} />}
              {compile.isPending ? "Compiling…" : compiled ? "Recompile" : "Compile"}
            </Button>
          </div>
        </div>
        <ErrorNote error={compile.error} />
      </div>

      {compiled ? (
        <div key={compiled.compile_id} className="rise" aria-busy={compile.isPending}>
          <span role="status" className="sr-only">
            {compiled.ready ? "Plan ready for review" : "The plan needs input"}
          </span>
          {stale && (
            <p role="status" className="mb-4 text-[13px] text-running">
              The request changed since this spec was compiled. Recompile with ⌘↵.
            </p>
          )}
          {!inspectorOpen && compiled.ready && !stale && (
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
              <span className="text-xs text-muted">
                {!trusted
                  ? "Review repository permissions before starting."
                  : "Choose an agent and start from the inspector."}
              </span>
              <Button onClick={onOpenInspector}>
                Run settings <ArrowRight size={14} />
              </Button>
            </div>
          )}
          <div className={stale ? "opacity-70" : ""}>
            <SpecView result={compiled} answers={answers} onAnswer={answer} />
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="max-w-[58ch] text-[13px] leading-relaxed text-muted">
            Compile turns your request into a plan you can review. It won’t edit files or start an agent.
            {planner &&
              (planner.provider === "offline"
                ? " Planning runs on this Mac and uses no tokens."
                : ` Planning calls ${choiceLabel(planner, providers.data)}.`)}
          </p>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <Hints
              onUse={
                !request.trim()
                  ? (text) => {
                      setRequest(text);
                      editor.current?.focus();
                    }
                  : undefined
              }
            />
            <button
              type="button"
              className="inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"
              onClick={onGuide}
            >
              How it works <ArrowUpRight size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );

  const inspector = (
    <div className="flex flex-col gap-7 p-5">
      <section className="flex flex-col gap-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <SlidersHorizontal size={15} />
          Run settings
        </h2>
        <ErrorNote error={settings.error ?? providers.error ?? save.error} />
        {agent && (
          <div className="flex flex-col gap-2">
            <span className="text-[12px] text-muted">Agent</span>
            <ModelPicker
              label="Agent"
              value={agent}
              providers={providers.data}
              loading={providers.isFetching}
              onChange={(implement) => setPicked({ ...picked, implement })}
            />
            {unavailable && (
              <p className="selectable text-xs leading-relaxed text-running">
                <Inline text={unavailable} />
              </p>
            )}
          </div>
        )}
        <Switch checked={review} onChange={setReview} label="Review risky changes" />
        {review && agent && (
          <ModelPicker
            label="Reviewer"
            value={ownReview ?? agent}
            providers={providers.data}
            loading={providers.isFetching}
            onChange={(choice) => setPicked({ ...picked, review: choice })}
          />
        )}
        <div className="flex justify-between text-xs text-muted">
          Maximum fix rounds <span className="font-mono">{prefs.rounds}</span>
        </div>
        {trust.isError && (
          <div>
            <ErrorNote error={trust.error} />
            <Button onClick={() => void trust.refetch()}>Retry trust check</Button>
          </div>
        )}
        <TrustReview root={project.root} expanded={!!compiled?.ready} />
        <Button variant="primary" size="lg" disabled={!canStart} onClick={runStart} shortcut="⌘⇧↵">
          {start.isPending ? "Starting…" : "Start run"}
        </Button>
        <p className="text-[11.5px] leading-relaxed text-faint">
          {!unavailable && startHint(compiled, stale, chosen, settings.isPending, trusted)}
        </p>
        <ErrorNote error={start.error} />
      </section>

      <TrustStatus root={project.root} />

      <Clause title="Readiness" aside={doctor.data ? summary(doctor.data) : undefined}>
        {doctor.isPending && <Empty>Checking this repository…</Empty>}
        <ErrorNote error={doctor.error} />
        {doctor.isError && <Button onClick={() => void doctor.refetch()}>Check again</Button>}
        {doctor.data && (
          <>
            <ul className="flex flex-col gap-3">
              {attention.map((f) => (
                <Finding key={f.name} finding={f} />
              ))}
            </ul>
            {passed.length > 0 && (
              <details>
                <summary className="cursor-pointer text-xs font-medium text-muted">
                  Passed checks ({passed.length})
                </summary>
                <ul className="mt-3 flex flex-col gap-3">
                  {passed.map((f) => (
                    <Finding key={f.name} finding={f} />
                  ))}
                </ul>
              </details>
            )}
          </>
        )}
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

function SaveChoice({ project, onSave }: { project: string; onSave: (forProject: boolean) => void }) {
  return (
    <div className="flex flex-col gap-2 border-t border-line px-4 py-3 text-[12px] text-faint">
      Applies to this task. Keep it for
      <div className="flex flex-wrap gap-1.5">
        <Button onClick={() => onSave(true)}>
          <span className="max-w-32 truncate">{project}</span>
        </Button>
        <Button onClick={() => onSave(false)}>All projects</Button>
      </div>
    </div>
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
  agent: Choice | null,
  checking: boolean,
  trusted: boolean,
) {
  if (agent === null)
    return checking ? "Reading your model settings…" : "Install Claude Code or Codex and sign in to run tasks.";
  if (compiled === null) return "Compile a task to enable the run. Runs use your agent account and quota.";
  if (stale) return "The request changed. Recompile before starting.";
  if (!compiled.ready) return "Answer the open questions and resolve errors first.";
  if (!trusted) return "Review and trust the listed commands before starting.";
  return "The agent edits a separate copy. Review the result before applying it to your checkout.";
}
