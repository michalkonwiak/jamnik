import { useMutation, useQueryClient } from "@tanstack/react-query";
import { open } from "@tauri-apps/plugin-dialog";
import type { View } from "../App";
import { type CoreStatus, call } from "../core/client";
import type { Initialized, Project } from "../core/protocol";
import { statusLabel, statusTone } from "../core/runs";
import { Dot, Kbd, Sygnet } from "../ui/kit";
import { keys, useRuns } from "./core";

export async function pickProject(): Promise<Project | null> {
  const dir = await open({ directory: true, title: "Open a repository" });
  return typeof dir === "string" ? call("projects.add", { repo: dir }) : null;
}

export function Sidebar({
  connected,
  status,
  init,
  projects,
  project,
  onProject,
  view,
  onView,
}: {
  connected: boolean;
  status: CoreStatus | null;
  init: Initialized | undefined;
  projects: Project[] | undefined;
  project: Project | null;
  onProject: (p: Project | null) => void;
  view: View;
  onView: (v: View) => void;
}) {
  const client = useQueryClient();
  const add = useMutation({
    mutationFn: pickProject,
    onSuccess: (p) => {
      if (!p) return;
      void client.invalidateQueries({ queryKey: keys.projects });
      onProject(p);
    },
  });
  const runs = useRuns(connected && project ? project.root : null);

  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-canvas">
      <div data-tauri-drag-region className="flex h-11 shrink-0 items-center justify-end pr-3">
        <span className="pointer-events-none flex items-center gap-1.5 text-muted">
          <Sygnet className="size-3.5 text-accent" />
          <span className="text-[11px] font-semibold tracking-[0.14em]">JAMNIK</span>
        </span>
      </div>

      <nav className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-2 pt-2 pb-3">
        <div className="flex flex-col gap-0.5">
          <div className="flex items-center justify-between px-2 pb-1">
            <span className="text-2xs font-semibold tracking-wider text-faint uppercase">
              Projects
            </span>
            <button
              type="button"
              disabled={!connected}
              onClick={() => add.mutate()}
              className="rounded px-1 text-[15px] leading-none text-faint hover:bg-sunken hover:text-ink disabled:opacity-40"
              aria-label="Open a repository"
              title="Open a repository"
            >
              +
            </button>
          </div>
          {projects?.map((p) => (
            <button
              type="button"
              key={p.root}
              onClick={() => onProject(p)}
              title={p.root}
              className={`flex h-7 items-center gap-2 rounded-md px-2 text-left text-[13px] ${
                project?.root === p.root
                  ? "bg-sunken font-medium text-ink"
                  : "text-muted hover:bg-sunken/60 hover:text-ink"
              }`}
            >
              <span className="truncate">{p.name}</span>
              {p.branch && (
                <span className="ml-auto truncate font-mono text-2xs text-faint">{p.branch}</span>
              )}
            </button>
          ))}
          {connected && projects?.length === 0 && (
            <p className="px-2 text-[12px] text-faint">No projects yet.</p>
          )}
          {add.error && <p className="px-2 text-[12px] text-refuted">{add.error.message}</p>}
        </div>

        {project && (
          <div className="flex flex-col gap-0.5">
            <span className="px-2 pb-1 text-2xs font-semibold tracking-wider text-faint uppercase">
              {project.name}
            </span>
            <button
              type="button"
              onClick={() => onView({ kind: "new" })}
              className={`flex h-7 items-center gap-2 rounded-md px-2 text-[13px] ${
                view.kind === "new"
                  ? "bg-sunken font-medium text-ink"
                  : "text-muted hover:bg-sunken/60 hover:text-ink"
              }`}
            >
              <span className="text-accent">+</span> New task
              <span className="ml-auto">
                <Kbd>⌘N</Kbd>
              </span>
            </button>
            {runs.data?.map((r) => (
              <button
                type="button"
                key={r.id}
                onClick={() => onView({ kind: "run", id: r.id })}
                className={`flex h-7 items-center gap-2 rounded-md px-2 text-left text-[13px] ${
                  view.kind === "run" && view.id === r.id
                    ? "bg-sunken font-medium text-ink"
                    : "text-muted hover:bg-sunken/60 hover:text-ink"
                }`}
              >
                <Dot tone={r.closed ? "neutral" : statusTone(r)} />
                <span className="font-mono text-2xs text-faint">#{r.id}</span>
                <span className="truncate">{statusLabel(r)}</span>
                <span className="ml-auto text-2xs text-faint">{r.agent}</span>
              </button>
            ))}
          </div>
        )}
      </nav>

      <footer className="flex h-9 shrink-0 items-center gap-2 border-t border-line px-4 text-2xs text-faint">
        <Dot
          tone={
            connected
              ? "confirmed"
              : status?.state === "starting" || status === null
                ? "running"
                : "refuted"
          }
        />
        <span className="truncate">
          {connected && init
            ? `Core ${init.core_version} · protocol ${init.protocol}`
            : status?.state === "missing"
              ? "Core not found"
              : status?.state === "stopped"
                ? "Core stopped"
                : "Starting Core…"}
        </span>
      </footer>
    </aside>
  );
}
