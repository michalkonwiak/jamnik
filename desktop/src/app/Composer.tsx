import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PreferencesContext } from "./preferences";
import { useContext, useEffect, useRef, useState } from "react";
import { call } from "../core/client";
import type { Choice, CompileResult, Project } from "../core/protocol";
import { blocked, choiceLabel } from "../core/models";
import { Button, Dog, ErrorNote, Inline, Quiet, Switch } from "../ui/kit";
import { useIdle, useWidth } from "../ui/Dog";
import { keys, useDoctor, useModelSettings, useProviders } from "./core";
import { ModelPicker } from "./ModelPicker";
import { useSaveChoice } from "./ModelSettings";
import { Workspace } from "./layout";
import { SpecView } from "./SpecView";
import { Findings, findingsSummary } from "./Findings";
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
      void client.invalidateQueries({ queryKey: keys.openRuns });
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

  // The editor takes the keyboard whenever this view comes up, not only the first time.
  useEffect(() => editor.current?.focus({ preventScroll: true }), []);
  const [track, width] = useWidth<HTMLDivElement>();
  const length = request.length < 90 && !compiled ? "short" : request.length < 260 ? "medium" : "long";
  // The dog grows with the request and goes the whole way while the plan is made.
  const reach = compile.isPending ? width : Math.min(width * 0.86, request.trim().length * 5);
  // Nothing to do for a while: it lies down until the next word.
  const asleep = useIdle(request.trim() === "", 20_000);
  const ready = compiled !== null && compiled.ready && !stale;

  const main = (
    <div className={`sheet flex flex-col ${compiled ? "" : "min-h-full"}`}>
      <h1 className="sr-only">New task</h1>
      <textarea
        ref={editor}
        readOnly={start.isPending}
        aria-label="Task request"
        value={request}
        data-length={length}
        onChange={(e) => setRequest(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || !e.metaKey) return;
          e.preventDefault();
          if (e.shiftKey) runStart();
          else if (canCompile) runCompile();
        }}
        placeholder="What should change?"
        rows={1}
        className={`ask field-sizing-content w-full resize-none overflow-y-auto bg-transparent !outline-none ${compiled ? "max-h-[32vh]" : "max-h-[52vh]"}`}
      />
      <div ref={track} className="mt-5 border-b border-line-strong">
        <Dog
          height={compiled ? 32 : 44}
          reach={reach}
          mood={compile.isPending ? "sniffing" : ready ? "glad" : asleep ? "asleep" : "still"}
          className="translate-y-px"
        />
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-3">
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
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant={ready ? "secondary" : "primary"}
            size="lg"
            disabled={!canCompile}
            shortcut="⌘↵"
            onClick={runCompile}
          >
            {compile.isPending ? "Compiling…" : compiled ? "Recompile" : "Compile"}
          </Button>
          {ready && !inspectorOpen && (
            <Button variant="primary" size="lg" onClick={onOpenInspector}>
              Run settings
            </Button>
          )}
        </div>
      </div>
      <div className="mt-4 empty:hidden">
        <ErrorNote error={compile.error} />
      </div>

      {compiled ? (
        <div key={compiled.compile_id} className="mt-10" aria-busy={compile.isPending}>
          <span role="status" className="sr-only">
            {compiled.ready ? "Plan ready for review" : "The plan needs input"}
          </span>
          {stale && (
            <p role="status" className="rise mb-5 text-[13px] font-medium text-running">
              The request changed since this plan was made. Recompile with ⌘↵.
            </p>
          )}
          <div className={`transition-opacity duration-150 ${stale ? "opacity-55" : ""}`}>
            <SpecView result={compiled} answers={answers} onAnswer={answer} />
          </div>
        </div>
      ) : (
        <div className="mt-auto flex flex-wrap items-end justify-between gap-x-10 gap-y-4 pt-10 text-[13px] leading-relaxed text-muted">
          <p className="max-w-[52ch]">
            Name the outcome and anything to leave alone. Compile turns it into a plan you can review; nothing is
            edited and no agent starts.
            {planner &&
              (planner.provider === "offline"
                ? " Planning runs on this Mac and uses no tokens."
                : ` Planning calls ${choiceLabel(planner, providers.data)}.`)}
          </p>
          <div className="flex gap-5">
            {!request.trim() && (
              <Quiet
                className="!text-[13px]"
                onClick={() => {
                  setRequest(EXAMPLE);
                  editor.current?.focus();
                }}
              >
                Use an example
              </Quiet>
            )}
            <Quiet className="!text-[13px]" onClick={onGuide}>
              How it works
            </Quiet>
          </div>
        </div>
      )}
    </div>
  );

  const inspector = (
    <>
      <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto p-5">
        <h2 className="text-[14px] font-semibold">Run settings</h2>
        <ErrorNote error={settings.error ?? providers.error ?? save.error} />
        {agent && (
          <div className="flex flex-col gap-1.5">
            <span className="text-[12px] text-faint">Agent</span>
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
        <div className="flex flex-col gap-3">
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
        </div>
        <div className="flex justify-between text-[12.5px] text-muted">
          Maximum fix rounds <span >{prefs.rounds}</span>
        </div>
        {trust.isError && (
          <div className="flex flex-col items-start gap-2">
            <ErrorNote error={trust.error} />
            <Button onClick={() => void trust.refetch()}>Retry trust check</Button>
          </div>
        )}
        <TrustReview root={project.root} expanded={!!compiled?.ready} />
        <TrustStatus root={project.root} />
        <section className="flex flex-col gap-3">
          <h3 className="flex justify-between text-[13px] font-semibold">
            Readiness
            {doctor.data && <span className="text-[12px] font-normal text-faint">{findingsSummary(doctor.data)}</span>}
          </h3>
          <Findings doctor={doctor} />
        </section>
      </div>
      <div className="flex shrink-0 flex-col gap-2.5 border-t border-line p-5">
        <ErrorNote error={start.error} />
        <Button variant="primary" size="lg" disabled={!canStart} onClick={runStart} shortcut="⌘⇧↵">
          {start.isPending ? "Starting…" : "Start run"}
        </Button>
        {!unavailable && (
          <p className="text-[12px] leading-relaxed text-faint">
            {startHint(compiled, stale, chosen, settings.isPending, trusted)}
          </p>
        )}
      </div>
    </>
  );

  return (
    <Workspace main={main} inspector={inspector} wide={wide} open={inspectorOpen} onClose={onCloseInspector} />
  );
}

const EXAMPLE = "Reject discounts over 100% in cart.py with a clear error. Keep the public API unchanged.";

function SaveChoice({ project, onSave }: { project: string; onSave: (forProject: boolean) => void }) {
  return (
    <div className="flex flex-col gap-2 bg-sunken px-4 py-3 text-[12px] text-muted">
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
