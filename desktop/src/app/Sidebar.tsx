import { BookMarked, ChartColumn, FileDiff, FolderGit2, GitPullRequest, FolderPlus } from "lucide-react";
import { useDeferredValue, useState, type ReactNode } from "react";
import type { View } from "../App";
import type { CoreStatus } from "../core/client";
import { tildify } from "../core/paths";
import type { Initialized, Project, RunBrief, RunView } from "../core/protocol";
import { statusLabel, statusTone } from "../core/runs";
import { Button, ErrorNote, Dot, Kbd, Sygnet } from "../ui/kit";
import { useOpenRuns, useRunSearch } from "./core";

export function Sidebar({
  connected,
  status,
  init,
  projects,
  project,
  runs,
  runError,
  retryRuns,
  onProject,
  onAdd,
  addError,
  view,
  onView,
}: {
  connected: boolean;
  status: CoreStatus | null;
  init: Initialized | undefined;
  projects: Project[] | undefined;
  project: Project | null;
  runs: RunView[] | undefined;
  runError: Error | null;
  retryRuns: () => void;
  onProject: (p: Project) => void;
  onAdd: () => void;
  addError: Error | null;
  view: View;
  onView: (v: View) => void;
}) {
  const [filter, setFilter] = useState("");
  const term = filter.trim().toLowerCase();
  const matches = term
    ? runs?.filter((r) =>
        [`#${r.id}`, r.intent, r.agent, r.model, ...r.models, statusLabel(r)].join(" ").toLowerCase().includes(term),
      )
    : runs;
  // The list holds the latest runs; older ones are found by Core.
  const older = useRunSearch(useDeferredValue(term), project?.root ?? null, !!project && (runs?.length ?? 0) >= LISTED);
  const listed = new Set(runs?.map((r) => r.id));
  const history = term ? (older.data?.filter((r) => !listed.has(r.id)) ?? []) : [];
  const open = useOpenRuns(connected);
  return (
    <aside className="flex h-full min-h-0 shrink-0 flex-col border-r border-line bg-canvas">
      <div data-tauri-drag-region className="h-12 shrink-0" />
      <div className="mb-6 flex items-center gap-2 px-4">
        <Sygnet className="w-12" />
        <span className="wordmark">JAMNIK</span>
      </div>

      <nav aria-label="Workspace" className="flex min-h-0 flex-1 flex-col overflow-y-auto pb-3">
        {project && (
          <div className="px-4 pt-1 pb-4">
            <div className="display mt-1 truncate text-[16px]" title={tildify(project.root)}>
              {project.name}
            </div>
            <div className="mt-1 flex items-center gap-1.5 font-mono text-[11px] text-faint">
              <svg
                viewBox="0 0 16 16"
                className="size-3"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.4"
                aria-hidden
              >
                <circle cx="4.5" cy="3.5" r="1.6" />
                <circle cx="4.5" cy="12.5" r="1.6" />
                <circle cx="11.5" cy="5.5" r="1.6" />
                <path d="M4.5 5.1v5.8M11.5 7.1c0 2.6-7 1.8-7 3.8" />
              </svg>
              <span className="truncate" title={project.branch ?? "detached"}>
                {project.branch ?? "detached"}
              </span>
              {project.languages[0] && (
                <span className="truncate">· {project.languages.slice(0, 2).join(", ")}</span>
              )}
            </div>
          </div>
        )}

        {project && (
          <div className="flex flex-col gap-px px-2">
            <Row active={view.kind === "new"} onClick={() => onView({ kind: "new" })}>
              <span className="flex size-4 items-center justify-center text-accent">
                <svg
                  viewBox="0 0 16 16"
                  className="size-3.5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  aria-hidden
                >
                  <path d="M8 3v10M3 8h10" strokeLinecap="round" />
                </svg>
              </span>
              <span className="font-medium text-ink">New task</span>
              <span className="ml-auto">
                <Kbd>⌘N</Kbd>
              </span>
            </Row>
            <Row active={view.kind === "changes"} onClick={() => onView({ kind: "changes" })}>
              <FileDiff size={16} className="shrink-0 text-muted" />
              <span>Changes</span>
              <span className="ml-auto">
                <Kbd>⌘1</Kbd>
              </span>
            </Row>
            <Row active={view.kind === "pulls"} onClick={() => onView({ kind: "pulls" })}>
              <GitPullRequest size={16} className="shrink-0 text-muted" />
              <span>Pull requests</span>
              <span className="ml-auto">
                <Kbd>⌘2</Kbd>
              </span>
            </Row>
            <Row active={view.kind === "usage"} onClick={() => onView({ kind: "usage" })}>
              <ChartColumn size={16} className="shrink-0 text-muted" />
              <span>Usage</span>
              <span className="ml-auto">
                <Kbd>⌘3</Kbd>
              </span>
            </Row>
            <Row active={view.kind === "project"} onClick={() => onView({ kind: "project" })}>
              <BookMarked size={16} className="shrink-0 text-muted" />
              <span>Project</span>
              <span className="ml-auto">
                <Kbd>⌘4</Kbd>
              </span>
            </Row>
          </div>
        )}

        {project && (
          <div className="mt-5 flex flex-col">
            <div className="flex items-baseline justify-between px-4 pb-1.5">
              <span className="eyebrow">Runs</span>
              {runs && runs.length > 0 && (
                <span className="font-mono text-[10.5px] text-faint">{runs.length}</span>
              )}
            </div>
            <div className="flex flex-col gap-px px-2">
              {runError && (
                <div className="px-2">
                  <ErrorNote error={runError} />
                  <Button onClick={retryRuns}>Retry loading runs</Button>
                </div>
              )}
              {!runs && !runError && connected && (
                <span role="status" className="px-2 text-xs text-faint">
                  Loading runs…
                </span>
              )}
              {runs && runs.length > 0 && (
                <input
                  type="search"
                  aria-label="Filter runs"
                  placeholder="Filter runs…"
                  className="mx-1 mb-2 min-w-0 rounded-md border border-line bg-surface px-2 py-1.5 text-xs"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                />
              )}
              {term && !matches?.length && !history.length && !older.isFetching && <span className="px-2 text-xs text-faint">No matching runs</span>}
              {matches?.map((r) => (
                <Row
                  key={r.id}
                  tall
                  active={view.kind === "run" && view.id === r.id}
                  onClick={() => onView({ kind: "run", id: r.id })}
                >
                  <span className="pt-[5px]">
                    <Dot tone={r.closed ? "neutral" : statusTone(r)} />
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className={`truncate ${r.closed ? "text-faint" : "text-ink"}`}>
                      {r.intent ?? `Run ${r.id}`}
                    </span>
                    <span className="flex gap-1.5 font-mono text-[10.5px] text-faint">
                      <span>#{r.id}</span>
                      <span>·</span>
                      <span>{statusLabel(r).toLowerCase()}</span>
                      <span>·</span>
                      <span className="truncate">{r.models[0] ?? r.model ?? r.agent}</span>
                    </span>
                  </span>
                </Row>
              ))}
              {history.map((r) => (
                <Row
                  key={r.id}
                  active={view.kind === "run" && view.id === r.id}
                  onClick={() => onView({ kind: "run", id: r.id })}
                >
                  <Dot tone={r.closed ? "neutral" : statusTone(r)} />
                  <span className="truncate">{r.intent ?? `Run ${r.id}`}</span>
                  <span className="ml-auto shrink-0 font-mono text-[10.5px] text-faint">#{r.id}</span>
                </Row>
              ))}
              {runs?.length === 0 && (
                <p className="px-2 py-1 text-[12px] leading-relaxed text-faint">No runs yet.</p>
              )}
            </div>
          </div>
        )}

        <div className="mt-auto flex flex-col pt-6">
          <div className="flex items-center justify-between px-4 pb-1.5">
            <span className="eyebrow">Projects</span>
            <button
              type="button"
              disabled={!connected}
              onClick={onAdd}
              className="flex h-5 items-center gap-1 rounded px-1 font-mono text-[10.5px] text-faint hover:bg-sunken hover:text-ink disabled:opacity-40"
              title="Open a repository (⌘O)"
            >
              <FolderPlus size={14} /> Open
            </button>
          </div>
          <div className="flex flex-col gap-px px-2">
            {projects?.map((p) => (
              <Row key={p.root} active={project?.root === p.root} onClick={() => onProject(p)} subtle>
                <FolderGit2 size={15} className="shrink-0" />
                <span className="truncate" title={tildify(p.root)}>
                  {p.name}
                </span>
                <Activity runs={open.data?.filter((r) => r.repo === p.root) ?? []} />
              </Row>
            ))}
            {connected && projects?.length === 0 && <p className="px-2 text-[12px] text-faint">None yet.</p>}
            {addError && <p className="px-2 text-[12px] text-refuted">{addError.message}</p>}
          </div>
        </div>
      </nav>

      <footer className="flex h-10 shrink-0 items-center gap-2 border-t border-line px-4">
        <span
          className="flex items-center gap-1.5 font-mono text-[10.5px] text-faint"
          title={coreTitle(status)}
        >
          <Dot
            tone={
              connected ? "confirmed" : status === null || status.state === "starting" ? "running" : "refuted"
            }
          />
          {connected && init ? `core ${init.core_version}` : coreLabel(status)}
        </span>
      </footer>
    </aside>
  );
}

/** Core lists this many of a project's latest runs. */
const LISTED = 50;

/** What a project's runs are doing: one still works, or some wait for a decision. */
function Activity({ runs }: { runs: RunBrief[] }) {
  const working = runs.some((r) => r.status === "running" && !r.interrupted);
  if (!runs.length) return null;
  const text = working
    ? "A run is working"
    : `${runs.length === 1 ? "1 run waits" : `${runs.length} runs wait`} for you to take or drop ${runs.length === 1 ? "it" : "them"}`;
  return (
    <span className="ml-auto flex shrink-0 items-center font-mono text-[10.5px] text-faint" title={text}>
      <span className="sr-only">{text}</span>
      <span aria-hidden>{working ? <Dot tone="running" /> : runs.length}</span>
    </span>
  );
}

function coreLabel(status: CoreStatus | null): string {
  if (status?.state === "missing") return "core missing";
  if (status?.state === "outdated") return "core outdated";
  if (status?.state === "stopped") return "core stopped";
  return "starting";
}

function coreTitle(status: CoreStatus | null): string {
  if (!status) return "Starting JAMNIK Core";
  return status.state === "missing" ? "jamnik was not found" : `${status.state}: jamnik serve`;
}

function Row({
  active,
  onClick,
  children,
  tall = false,
  subtle = false,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
  tall?: boolean;
  subtle?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? (subtle ? "location" : "page") : undefined}
      className={`relative flex w-full gap-2.5 rounded-[7px] px-2 text-left text-[13px] transition-colors ${
        tall ? "py-2 items-start" : "h-9 items-center"
      } ${active ? "bg-surface font-medium" : `hover:bg-sunken/70 ${subtle ? "text-muted" : ""}`}`}
    >
      {children}
    </button>
  );
}
