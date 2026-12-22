import type { Project, RunBrief } from "../core/protocol";
import { tildify } from "../core/paths";
import { Glyph, Mark } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Runner, Trail } from "../ui/Stretch";
import { useOpenRuns } from "./core";
import { DOCKED, useWide } from "./layout";

export type Stage = "work" | "changes" | "pulls" | "usage" | "project";

/** In the order a change travels; ⌘1 to ⌘5 follow it, and so does the direction views come from. */
export const STAGES: { stage: Stage; label: string; short?: string }[] = [
  { stage: "work", label: "Work" },
  { stage: "changes", label: "Changes" },
  { stage: "pulls", label: "Pull requests", short: "Pulls" },
  { stage: "usage", label: "Usage" },
  { stage: "project", label: "Project" },
];

/** The top of the window: whose work it is, where in it you are, and the way to everything else. */
export function Header({
  project,
  projects,
  stage,
  onStage,
  onProject,
  onAdd,
  working,
  panes,
  terminal,
  onCommands,
  onSettings,
}: {
  project: Project | null;
  projects: Project[];
  stage: Stage;
  onStage: (stage: Stage) => void;
  onProject: (p: Project) => void;
  onAdd: () => void;
  /** An agent works in this project now. */
  working: boolean;
  /** The side panes of the current view, when it has them. */
  panes: { runs: boolean; onRuns: () => void; inspector: boolean; onInspector: () => void } | null;
  terminal: { shown: boolean; onToggle: () => void } | null;
  onCommands: () => void;
  onSettings: () => void;
}) {
  const roomy = useWide(DOCKED);
  return (
    <header data-tauri-drag-region className="spine">
      {project ? (
        <>
          <Switcher project={project} projects={projects} roomy={roomy} onProject={onProject} onAdd={onAdd} />
          <nav aria-label="Workspace" className="relative flex items-stretch md:ml-3">
            {STAGES.map(({ stage: s, label, short }, i) => (
              <button
                key={s}
                type="button"
                data-stretch={s}
                aria-current={stage === s ? "page" : undefined}
                aria-label={label}
                title={`${label} (⌘${i + 1})`}
                onClick={() => onStage(s)}
                className={`stage ${s === "usage" ? "min-[850px]:ml-5" : ""}`}
              >
                {roomy ? label : (short ?? label)}
              </button>
            ))}
            <Runner at={stage} inset={roomy ? 12 : 7} height={15} mood={working ? "walking" : "still"} className="bottom-0" />
          </nav>
        </>
      ) : (
        <span className="wordmark self-center">JAMNIK</span>
      )}
      <div className="ml-auto flex items-center">
        {panes && (
          <button
            type="button"
            className="icon-btn"
            aria-label="Toggle navigation"
            aria-pressed={panes.runs}
            title="Runs (⌘B)"
            onClick={panes.onRuns}
          >
            <Glyph name="left" size={16} />
          </button>
        )}
        {panes && (
          <button
            type="button"
            className="icon-btn"
            aria-label="Toggle the inspector"
            aria-pressed={panes.inspector}
            title="Details (⌘\)"
            onClick={panes.onInspector}
          >
            <Glyph name="side" size={16} />
          </button>
        )}
        {terminal && (
          <button
            type="button"
            className="icon-btn"
            aria-label="Toggle the terminal"
            aria-pressed={terminal.shown}
            title="Terminal (⌘J)"
            onClick={terminal.onToggle}
          >
            <Glyph name="prompt" size={16} />
          </button>
        )}
        <button type="button" className="icon-btn" aria-label="Commands" title="Search and commands (⌘K)" onClick={onCommands}>
          <Glyph name="search" size={16} />
        </button>
        <button type="button" className="icon-btn" aria-label="Settings" title="Settings (⌘,)" onClick={onSettings}>
          <Glyph name="tune" size={16} />
        </button>
      </div>
    </header>
  );
}

function Switcher({
  project,
  projects,
  roomy,
  onProject,
  onAdd,
}: {
  project: Project;
  projects: Project[];
  roomy: boolean;
  onProject: (p: Project) => void;
  onAdd: () => void;
}) {
  const open = useOpenRuns(true);
  const elsewhere = open.data?.some((r) => r.repo !== project.root) ?? false;
  return (
    <Popover
      label={`Project: ${project.name}`}
      width={340}
      triggerClass="icon-btn self-center !justify-start px-2 max-w-64"
      trigger={
        roomy ? (
          <>
            <span className="truncate text-[14px] font-semibold text-ink">{project.name}</span>
            <span className="min-w-8 truncate font-mono text-[10.5px] text-faint">{project.branch ?? "detached"}</span>
            <Glyph name="down" size={8} className={elsewhere ? "text-running" : "text-faint"} />
          </>
        ) : (
          <Glyph name="folder" size={16} />
        )
      }
    >
      {(close) => (
        <Trail className="p-1.5">
          {projects.map((p) => (
            <button
              key={p.root}
              type="button"
              data-row
              autoFocus={p.root === project.root}
              aria-current={p.root === project.root ? "true" : undefined}
              onClick={() => {
                close();
                onProject(p);
              }}
              className="flex w-full items-center gap-3 px-3 py-2 text-left"
            >
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[13.5px] font-medium">{p.name}</span>
                <span className="truncate text-[12px] text-faint">{tildify(p.root)}</span>
              </span>
              <Standing runs={open.data?.filter((r) => r.repo === p.root) ?? []} />
            </button>
          ))}
          <button
            type="button"
            data-row
            onClick={() => {
              close();
              onAdd();
            }}
            className="mt-1.5 flex w-full items-center gap-2.5 px-3 py-2.5 text-left text-[13px] text-muted"
          >
            <Glyph name="plus" /> Open a repository
            <kbd className="ml-auto font-sans text-[11.5px] text-faint">⌘O</kbd>
          </button>
        </Trail>
      )}
    </Popover>
  );
}

/** What a project's runs are doing: one still works, or some wait for a decision. */
function Standing({ runs }: { runs: RunBrief[] }) {
  if (!runs.length) return null;
  if (runs.some((r) => r.status === "running" && !r.interrupted))
    return (
      <span className="flex shrink-0 items-center gap-2 text-[12px] text-muted">
        <Mark tone="running" size={10} /> working
      </span>
    );
  return <span className="shrink-0 text-[12px] text-muted">{runs.length} waiting</span>;
}

