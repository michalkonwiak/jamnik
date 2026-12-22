import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PreferencesContext, UpdatePreferences } from "./preferences";
import { useContext, useDeferredValue, useEffect, useRef, useState } from "react";
import { call } from "../core/client";
import { asked, gated, type Level } from "../core/help";
import { edits, modeInfo } from "../core/modes";
import { blocked, choiceLabel } from "../core/models";
import { codeText, named } from "../core/limits";
import type { CapsInput, Choice, CompileResult, Mode, Project, Tree } from "../core/protocol";
import { Button, Callout, Dog, ErrorNote, Inline, Quiet, Segmented, Switch } from "../ui/kit";
import { useIdle, useWidth } from "../ui/Dog";
import { keys, useDoctor, useModelSettings, useProviders } from "./core";
import { CodeMenu } from "./CodeMenu";
import { RunLimits } from "./Limits";
import { HelpMenu } from "./HelpMenu";
import { ImageButton, Images, MessageField, useImages } from "./Message";
import { ModeMenu } from "./ModeMenu";
import { ModelPicker } from "./ModelPicker";
import { useSaveChoice } from "./ModelSettings";
import { Workspace } from "./layout";
import { SpecView } from "./SpecView";
import { Findings, findingsSummary } from "./Findings";
import { TrustReview, TrustStatus, useTrust } from "./TrustPanel";

/** A request not sent yet, with the mode the user picked for it, if any. */
export interface Draft {
  text: string;
  mode: Mode | null;
  /** A branch or commit to work from; unset: the files as they are. */
  code?: string | null;
  basis?: Basis;
  /** Pictures that go with it, by id. */
  images?: string[];
}

/** The run this one goes on from. */
export interface Basis {
  run: number;
  agent: Choice;
  /** Go on from its conversation, rather than from the text of its answer. */
  carry: boolean;
}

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
  drafts: Map<string, Draft>;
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
  const updatePrefs = useContext(UpdatePreferences);
  const level = prefs.level;
  const ownTools = prefs.ownTools.includes(project.root);
  const [draft, setDraft] = useState<Draft>(() => drafts.get(project.root) ?? { text: "", mode: null });
  const { text: request, mode: pickedMode, code = null, basis, images = [] } = draft;
  function keep(change: Partial<Draft>) {
    const next = { ...draft, ...change };
    setDraft(next);
    if (next.text || next.mode || next.code || next.basis || next.images?.length) drafts.set(project.root, next);
    else drafts.delete(project.root);
  }
  const setRequest = (text: string) => keep({ text });
  const words = useDeferredValue(request.trim());
  const route = useQuery({
    queryKey: ["route", words],
    queryFn: () => call("route", { request: words }),
    enabled: words !== "",
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    gcTime: 30_000,
  });
  const read = words ? (route.data ?? null) : null;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [compiled, setCompiled] = useState<CompileResult | null>(null);
  // A choice made here applies to this task only, until it is saved for the project.
  const [picked, setPicked] = useState<{ implement?: Choice; review?: Choice }>({});
  const [limits, setLimits] = useState<CapsInput>({});
  const [reviewOverride, setReview] = useState<boolean | null>(null);
  const review = reviewOverride ?? prefs.review;
  // A change that builds on an answer starts with the agent that gave it.
  const agent = picked.implement ?? basis?.agent ?? settings.data?.implement.choice ?? null;
  // Unless set on its own, the review follows the implementing model, this task's choice included.
  const ownReview = picked.review ?? (settings.data?.review.scope === "default" ? null : settings.data?.review.choice);
  const planner = settings.data?.compile.choice;
  const unavailable = agent && blocked(providers.data?.find((p) => p.name === agent.provider));
  const chosen = agent && !unavailable ? agent : null;

  const compile = useMutation({
    mutationFn: (withAnswers: Record<string, string>) =>
      call("compile", { repo: project.root, request: request.trim(), answers: withAnswers, ...asked(level, pickedMode, read?.mode ?? null), ref: code, basis_run: basis?.run }),
    onSuccess: (result) => {
      // A change has a plan to look over. Anything else has nothing to approve, so it starts.
      if (gated(level, result.spec.mode)) setCompiled(result);
      else start.mutate(result);
    },
  });
  const start = useMutation({
    mutationFn: ({ compile_id, spec }: CompileResult) =>
      call("runs.start", {
        repo: project.root,
        compile_id,
        agent: chosen ? (chosen.provider as "claude" | "codex") : null,
        agent_model: chosen?.model,
        effort: chosen?.effort,
        reviewer: picked.review ?? null,
        review,
        help: asked(level, null, null).help,
        images,
        user_tools: ownTools,
        max_rounds: spec.mode === "autopilot" ? null : prefs.rounds,
        max_tokens: limits.max_tokens,
        max_context: limits.max_context,
        max_usd: costs ? limits.max_usd : null,
        ref: code,
        basis_run: basis?.run,
        carry: basis?.carry,
      }),
    onSuccess: ({ run_id }) => {
      if (drafts.get(project.root)?.text === request) drafts.delete(project.root);
      void client.invalidateQueries({ queryKey: keys.runs(project.root) });
      void client.invalidateQueries({ queryKey: keys.openRuns });
      onStarted(run_id);
    },
  });

  // A spec describes the code and the request it was compiled from; editing the request makes it stale.
  const stale =
    compiled !== null &&
    (compiled.spec.raw !== request.trim() ||
      compiled.tree.ref !== code ||
      (compiled.spec.mode === "autopilot") !== (level === "autopilot") ||
      !gated(level, pickedMode ?? compiled.spec.mode));
  const readMode = pickedMode ?? read?.mode ?? null;
  const mode = asked(level, pickedMode, readMode).mode ?? readMode;
  /** Starts from here, without a plan to look over. */
  const direct = !gated(level, mode ?? "implement");
  const busy = compile.isPending || start.isPending;
  // Read again while it is on screen: the user keeps working on the files.
  const tree = useQuery({
    queryKey: [...keys.git(project.root), "tree", mode, code],
    queryFn: () => call("tree.preview", { repo: project.root, mode: mode!, ref: code }),
    enabled: mode !== null,
    placeholderData: keepPreviousData,
    refetchInterval: 4000,
    retry: false,
  });
  const maker = agent && mode !== "verify" ? providers.data?.find((p) => p.name === agent.provider) : undefined;
  const noPictures = agent && maker && !maker.sees_images ? `JAMNIK cannot send pictures to ${maker.label} yet` : null;
  const pictures = useImages(images, (next) => keep({ images: next }), noPictures);
  const proposed = useQuery({
    queryKey: [...keys.usage, "budget", project.root, mode, agent?.provider, agent?.effort, stale ? null : compiled?.compile_id],
    queryFn: () =>
      call("budget.propose", {
        repo: project.root,
        mode: mode!,
        agent: agent!.provider as "claude" | "codex",
        effort: agent!.effort,
        compile_id: stale ? null : compiled?.compile_id,
      }),
    enabled: mode !== null && mode !== "verify" && !!agent && agent.provider !== "offline",
    placeholderData: keepPreviousData,
  });
  const costs = proposed.data?.holds.some((h) => h.limit === "usd" && h.stop !== "never") ?? false;
  const refused = !!proposed.data?.problem || tree.isError;
  const canCompile =
    request.trim().length > 0 && !busy && !(direct && refused) && (!direct || (trusted && (mode === "verify" || chosen !== null)));
  const canStart =
    compiled !== null &&
    compiled.ready &&
    !stale &&
    chosen !== null &&
    !refused &&
    trusted &&
    !compile.isPending &&
    !start.isPending;

  const runCompile = () => {
    setAnswers({});
    compile.mutate({});
  };
  const runStart = () => {
    if (canStart) start.mutate(compiled);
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
  const reach = busy ? width : Math.min(width * 0.86, request.trim().length * 5);
  // Nothing to do for a while: it lies down until the next word.
  const asleep = useIdle(request.trim() === "", 20_000);
  const ready = compiled !== null && compiled.ready && !stale;

  const main = (
    <div className={`sheet flex flex-col ${compiled ? "" : "min-h-full"}`}>
      <h1 className="sr-only">New task</h1>
      {basis && (
        <BuildsOn
          basis={basis}
          forks={agent?.provider === basis.agent.provider && (maker?.can_fork ?? false)}
          onChange={(next) => keep({ basis: next })}
        />
      )}
      <MessageField
        field={editor}
        project={project}
        provider={agent?.provider ?? null}
        readOnly={start.isPending}
        label="Task request"
        value={request}
        data-length={length}
        onChange={setRequest}
        onPictures={pictures.take}
        onSend={(shift) => {
          if (shift) runStart();
          else if (canCompile) runCompile();
        }}
        placeholder="Ask about this project, or say what to change"
        className={`ask field-sizing-content w-full resize-none overflow-y-auto bg-transparent !outline-none ${compiled ? "max-h-[32vh]" : "max-h-[52vh]"}`}
      />
      <div className="mt-3 empty:hidden">
        <Images images={images} onImages={(next) => keep({ images: next })} error={pictures.error} />
      </div>
      <div ref={track} className="mt-5 border-b border-line-strong">
        <Dog
          height={compiled ? 32 : 44}
          reach={reach}
          mood={busy ? "sniffing" : ready ? "glad" : asleep ? "asleep" : "still"}
          className="translate-y-px"
        />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-3">
        <ModeMenu
          picked={pickedMode}
          route={read}
          disabled={busy}
          onPick={(next) => {
            keep({ mode: next });
            editor.current?.focus();
          }}
        />
        {mode !== "verify" && (
          <HelpMenu level={level} disabled={busy} onPick={(next: Level) => updatePrefs({ level: next })} />
        )}
        {agent && mode !== "verify" && (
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
        <CodeMenu project={project} picked={code} disabled={busy} onPick={(ref) => keep({ code: ref })} />
        {mode !== "verify" && <ImageButton take={pictures.take} />}
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant={ready ? "secondary" : "primary"}
            size="lg"
            disabled={!canCompile}
            shortcut="⌘↵"
            onClick={runCompile}
          >
            {busy
              ? direct
                ? "Starting…"
                : "Compiling…"
              : direct
                ? mode ? modeInfo(mode).start : "Start"
                : compiled
                  ? "Recompile"
                  : "Compile"}
          </Button>
          {ready && !inspectorOpen && (
            <Button variant="primary" size="lg" onClick={onOpenInspector}>
              Run settings
            </Button>
          )}
        </div>
      </div>
      <div className="mt-4 flex flex-col gap-4 empty:hidden">
        <ErrorNote error={compile.error ?? (direct ? start.error : null) ?? tree.error} />
        {mode && tree.data && !tree.isError && <Code tree={tree.data} />}
        {maker?.installed && ownTools && (
          <Callout tone="refuted" title="This run gets your MCP servers and CLI settings">
            {maker.reach_with_own.says} Project, Tools turns this off.
          </Callout>
        )}
        {maker?.installed && !ownTools && maker.reach.protection === "none" && (
          <Callout tone="refuted" title="The agent is not kept away from your secrets">
            {maker.reach.says}
          </Callout>
        )}
        {direct && proposed.data?.problem && <ErrorNote error={proposed.data.problem} />}
        {direct && <TrustReview root={project.root} />}
        {direct && mode !== "verify" && unavailable && (
          <p className="selectable text-[13px] text-running">
            <Inline text={unavailable} />
          </p>
        )}
      </div>

      {compiled ? (
        <div key={compiled.compile_id} className="mt-10" aria-busy={compile.isPending}>
          <span role="status" className="sr-only">
            {compiled.ready ? "Plan ready for review" : "The plan needs input"}
          </span>
          {stale && (
            <p role="status" className="rise mb-5 text-[13px] font-medium text-running">
              The request or the code it is for changed since this plan was made. Recompile with ⌘↵.
            </p>
          )}
          <div className={`transition-opacity duration-150 ${stale ? "opacity-55" : ""}`}>
            <SpecView result={compiled} answers={answers} onAnswer={answer} />
          </div>
        </div>
      ) : (
        <div className="mt-auto flex flex-wrap items-end justify-between gap-x-10 gap-y-4 pt-10 text-[13px] leading-relaxed text-muted">
          <p className="max-w-[56ch]" role="status">
            {mode === null
              ? "Type @ for a file and $ for a skill. Paste a picture to send it along."
              : direct
                ? DIRECT[mode === "verify" ? "verify" : edits(mode) ? (level === "direct" ? "change" : "checked") : "answer"]
                : `Compile makes a plan you can review; nothing is edited and no agent starts.${
                    !planner || planner.provider === "offline"
                      ? " Planning runs on this Mac and uses no tokens."
                      : ` Planning calls ${choiceLabel(planner, providers.data)}.`
                  }`}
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
        <div className="flex flex-col gap-1">
          <h2 className="text-[14px] font-semibold">Run settings</h2>
          {mode && <p className="text-[12.5px] leading-relaxed text-muted">{modeInfo(mode).does}</p>}
        </div>
        <ErrorNote error={settings.error ?? providers.error ?? save.error} />
        {agent && mode !== "verify" && (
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
        {mode !== "verify" && <RunLimits budget={proposed.data} value={limits} onChange={setLimits} />}
        {maker?.installed && !ownTools && (
          <section className="flex flex-col gap-1.5">
            <h3 className="text-[13px] font-semibold">What the agent can read</h3>
            <p className="selectable text-[12.5px] leading-relaxed text-muted">{maker.reach.says}</p>
          </section>
        )}
        {mode !== null && !direct && (
          <>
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
          Maximum fix rounds <span>{mode === "autopilot" ? 4 : prefs.rounds}</span>
        </div>
          </>
        )}
        {trust.isError && (
          <div className="flex flex-col items-start gap-2">
            <ErrorNote error={trust.error} />
            <Button onClick={() => void trust.refetch()}>Retry trust check</Button>
          </div>
        )}
        {!direct && <TrustReview root={project.root} expanded={!!compiled?.ready} />}
        <TrustStatus root={project.root} />
        <section className="flex flex-col gap-3">
          <h3 className="flex justify-between text-[13px] font-semibold">
            Readiness
            {doctor.data && <span className="text-[12px] font-normal text-faint">{findingsSummary(doctor.data)}</span>}
          </h3>
          <Findings doctor={doctor} />
        </section>
      </div>
      {!direct && (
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
      )}
    </>
  );

  return (
    <Workspace main={main} inspector={inspector} wide={wide} open={inspectorOpen} onClose={onCloseInspector} />
  );
}

const DIRECT = {
  change: "One agent turn, in a separate copy of the code. Nothing checks the result until you ask for it.",
  checked: "One agent turn, in a separate copy of the code. Then your project's checks run, which use no model.",
  answer:
    "One agent turn. It can read but not edit: no branch, no checks, nothing to take. What it may read and spend is in the run settings.",
  verify: "Runs your project's own test, lint, and type checks on the files as they are. No model, no tokens.",
};

const EXAMPLE = "Reject discounts over 100% in cart.py with a clear error. Keep the public API unchanged.";

/** Which code the run works on, and what of it stays out. */
function Code({ tree }: { tree: Tree }) {
  return (
    <p className="selectable text-[13px] leading-relaxed text-muted">
      {codeText(tree)}
      {tree.left_out.length > 0 && (
        <span className="font-medium text-ink"> Not in it, by name, place, or size: {named(tree.left_out)}.</span>
      )}
      {tree.ignored.length > 0 && ` Files git ignores are not in it: ${named(tree.ignored)}.`}
    </p>
  );
}

function BuildsOn({
  basis,
  forks,
  onChange,
}: {
  basis: Basis;
  /** Whether the agent picked can go on from that conversation. */
  forks: boolean;
  onChange: (basis: Basis | undefined) => void;
}) {
  return (
    <div className="rise mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
      <span className="font-medium">Goes on from run #{basis.run}</span>
      {forks ? (
        <Segmented
          label="What it starts with"
          value={basis.carry ? "carry" : "text"}
          options={[
            { value: "carry", label: "Its conversation", title: "The agent keeps what it read, unless that is very long" },
            { value: "text", label: "Only its answer", title: "A new conversation that starts with the answer's text" },
          ]}
          onChange={(v) => onChange({ ...basis, carry: v === "carry" })}
        />
      ) : (
        <span className="text-muted">This agent starts from the answer's text.</span>
      )}
      <Quiet onClick={() => onChange(undefined)}>Remove</Quiet>
    </div>
  );
}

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
  if (stale) return "The request or its code changed. Recompile before starting.";
  if (!compiled.ready) return "Answer the open questions and resolve errors first.";
  if (!trusted) return "Review and trust the listed commands before starting.";
  return "The agent edits a separate copy. Review the result before applying it to your checkout.";
}
