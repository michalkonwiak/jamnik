import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { pickProject } from "./app/actions";
import { Composer } from "./app/Composer";
import { CoreGate } from "./app/CoreGate";
import { keys, useCoreStatus, useInitialize, useRunEvents, useRuns } from "./app/core";
import { useWide } from "./app/layout";
import { Palette } from "./app/Palette";
import { RunPanel } from "./app/RunPanel";
import { Sidebar } from "./app/Sidebar";
import { useTheme } from "./app/theme";
import { Welcome } from "./app/Welcome";
import { call } from "./core/client";
import { setHome } from "./core/paths";
import { PROTOCOL, type Project } from "./core/protocol";
import { Kbd } from "./ui/kit";

const LAST_PROJECT = "jamnik.project";

export type View = { kind: "new" } | { kind: "run"; id: number };

export function App() {
  const client = useQueryClient();
  const status = useCoreStatus();
  const ready = status?.state === "ready";
  const init = useInitialize(ready);
  if (init.data) setHome(init.data.home);
  useRunEvents(ready);
  const [theme, setTheme] = useTheme();
  const wide = useWide();

  // A major protocol change means this app and Core disagree on the contract.
  const compatible = init.data?.protocol.split(".")[0] === PROTOCOL.split(".")[0];
  const connected = ready && init.isSuccess && compatible;

  const projects = useQuery({
    queryKey: keys.projects,
    queryFn: () => call("projects.list", {}),
    enabled: connected,
  });
  // The open project survives a restart; with nothing remembered, the newest one opens.
  const [root, setRoot] = useState<string | null>(() => localStorage.getItem(LAST_PROJECT));
  const project = projects.data?.find((p) => p.root === root) ?? projects.data?.at(-1) ?? null;
  const runs = useRuns(connected && project ? project.root : null);

  const [view, setView] = useState<View>({ kind: "new" });
  const [palette, setPalette] = useState(false);
  const [inspector, setInspector] = useState<boolean | null>(null);
  const inspectorOpen = inspector ?? wide;

  const openProject = (p: Project) => {
    setRoot(p.root);
    localStorage.setItem(LAST_PROJECT, p.root);
    setView({ kind: "new" });
  };
  const add = useMutation({
    mutationFn: pickProject,
    onSuccess: (p) => {
      if (!p) return;
      void client.invalidateQueries({ queryKey: keys.projects });
      openProject(p);
    },
  });

  const openRepository = add.mutate;

  // Resizing across the breakpoint resets the inspector to that width's default.
  useEffect(() => setInspector(null), [wide]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.metaKey || e.altKey || e.ctrlKey) return;
      const key = e.key.toLowerCase();
      if (key === "k") {
        e.preventDefault();
        setPalette((o) => !o);
      } else if (!connected) {
        return;
      } else if (key === "n" && project) {
        e.preventDefault();
        setView({ kind: "new" });
      } else if (key === "o") {
        e.preventDefault();
        openRepository();
      } else if (key === "\\") {
        e.preventDefault();
        setInspector(!inspectorOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [connected, project, inspectorOpen, openRepository]);

  const title = !connected || !project ? null : view.kind === "new" ? "New task" : `Run ${view.id}`;
  const workspace = {
    wide,
    inspectorOpen,
    onCloseInspector: () => setInspector(false),
    onStarted: (id: number) => setView({ kind: "run", id }),
  };

  return (
    <div className="flex h-full">
      <Sidebar
        connected={connected}
        status={status}
        init={init.data}
        projects={projects.data}
        project={project}
        runs={runs.data}
        onProject={openProject}
        onAdd={() => add.mutate()}
        addError={add.error}
        view={view}
        onView={setView}
      />
      <main className="flex min-w-0 flex-1 flex-col bg-surface">
        <header
          data-tauri-drag-region
          className="flex h-11 shrink-0 items-center gap-3 border-b border-line px-5"
        >
          {title && project && (
            <nav
              aria-label="Location"
              className="pointer-events-none flex min-w-0 items-center gap-2 text-[12.5px]"
            >
              <span className="truncate text-faint">{project.name}</span>
              <span className="text-line-strong">/</span>
              <span className="font-medium whitespace-nowrap">{title}</span>
            </nav>
          )}
          <div className="ml-auto flex items-center gap-1">
            <button
              type="button"
              onClick={() => setPalette(true)}
              className="flex h-7 items-center gap-2 rounded-[7px] px-2 text-[12px] text-faint hover:bg-sunken hover:text-ink"
            >
              Commands <Kbd>⌘K</Kbd>
            </button>
            {connected && project && (
              <button
                type="button"
                onClick={() => setInspector(!inspectorOpen)}
                aria-pressed={inspectorOpen}
                aria-label="Toggle the inspector"
                title="Toggle the inspector (⌘\)"
                className={`flex size-7 items-center justify-center rounded-[7px] hover:bg-sunken ${
                  inspectorOpen ? "text-ink" : "text-faint"
                }`}
              >
                <svg
                  viewBox="0 0 16 16"
                  className="size-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.3"
                  aria-hidden
                >
                  <rect x="1.5" y="2.5" width="13" height="11" rx="2" />
                  <path d="M10 2.5v11" />
                </svg>
              </button>
            )}
          </div>
        </header>
        {!connected ? (
          <CoreGate status={status} init={init} />
        ) : project === null ? (
          <Welcome onOpen={() => add.mutate()} pending={add.isPending} error={add.error} />
        ) : view.kind === "new" ? (
          <Composer key={project.root} project={project} {...workspace} />
        ) : (
          <RunPanel
            key={`${project.root}#${view.id}`}
            project={project}
            runId={view.id}
            {...workspace}
          />
        )}
      </main>
      <Palette
        open={palette}
        onOpenChange={setPalette}
        projects={projects.data ?? []}
        project={connected ? project : null}
        runs={runs.data ?? []}
        theme={theme}
        actions={{
          newTask: () => setView({ kind: "new" }),
          openRepository: () => add.mutate(),
          toggleInspector: () => setInspector(!inspectorOpen),
          setTheme,
          openProject,
          openRun: (id) => setView({ kind: "run", id }),
        }}
      />
    </div>
  );
}
