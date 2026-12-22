import { Guide } from "./app/Guide";
import { readLocal, saveLocal } from "./app/storage";
import { PanelLeft, PanelRight, Search, Settings2, Moon, Sun } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState } from "react";
import { PreferencesContext, usePreferences } from "./app/preferences";
import { Settings } from "./app/Settings";
import { pickProject } from "./app/actions";
import { Composer } from "./app/Composer";
import { CoreGate } from "./app/CoreGate";
import { keys, useCoreStatus, useInitialize, useRunEvents, useRuns } from "./app/core";
import { Panel, useWide } from "./app/layout";

import { RunPanel } from "./app/RunPanel";
import { Sidebar } from "./app/Sidebar";
import { ChangesView } from "./app/ChangesView";
import { PullsView } from "./app/PullsView";
import { ProjectView } from "./app/ProjectView";
import { UsageView } from "./app/UsageView";
import { useTheme } from "./app/theme";
import { Welcome } from "./app/Welcome";
import { getCurrentWindow, UserAttentionType } from "@tauri-apps/api/window";
import { call, inDesktop } from "./core/client";
import { setHome } from "./core/paths";
import { PROTOCOL, type Project } from "./core/protocol";
import { Button, ErrorNote, Kbd } from "./ui/kit";

const Palette = lazy(() => import("./app/Palette"));
const LAST_PROJECT = "jamnik.project";

export type View = { kind: "new" } | { kind: "run"; id: number } | { kind: "changes" } | { kind: "pulls" } | { kind: "usage" } | { kind: "project" };

const TITLES = { new: "New task", changes: "Changes", pulls: "Pull requests", usage: "Usage", project: "Project" };

export function App() {
  const client = useQueryClient();
  const status = useCoreStatus();
  const ready = status?.state === "ready";
  const init = useInitialize(ready);
  if (init.data) setHome(init.data.home);
  const [theme, setTheme, themeError] = useTheme();
  const preferences = usePreferences();
  useRunEvents(ready, () => {
    if (preferences.values.attention && inDesktop && !document.hasFocus())
      void getCurrentWindow()
        .requestUserAttention(UserAttentionType.Informational)
        .catch(() => console.warn("Dock attention unavailable"));
  });
  const [dialog, setDialog] = useState<"settings" | "commands" | "guide" | null>(null);
  const [drafts] = useState(() => new Map<string, string>());
  const [messages] = useState(() => new Map<string, string>());
  const wide = useWide();
  const docked = useWide(850);
  const [navigation, setNavigation] = useState<boolean | null>(null);
  useEffect(() => setNavigation(null), [docked]);

  // A major protocol change means this app and Core disagree on the contract.
  const compatible = init.data?.protocol.split(".")[0] === PROTOCOL.split(".")[0];
  const connected = ready && init.isSuccess && compatible;

  const projects = useQuery({
    queryKey: keys.projects,
    queryFn: () => call("projects.list", {}),
    enabled: connected,
  });
  // The open project survives a restart; with nothing remembered, the newest one opens.
  const [root, setRoot] = useState<string | null>(() => readLocal(LAST_PROJECT));
  const project = projects.data?.find((p) => p.root === root) ?? projects.data?.at(-1) ?? null;
  const runs = useRuns(connected && project ? project.root : null);

  const [view, setView] = useState<View>({ kind: "new" });
  const palette = dialog === "commands";
  const [inspector, setInspector] = useState<boolean | null>(null);
  const inspectorOpen = inspector ?? wide;

  const openProject = (p: Project) => {
    if (!docked) setNavigation(false);
    setRoot(p.root);
    saveLocal(LAST_PROJECT, p.root);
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

  const title = !connected || !project ? null : view.kind === "run" ? `Run ${view.id}` : TITLES[view.kind];
  const hasInspector = view.kind === "new" || view.kind === "run";
  const showNav = navigation ?? (docked && !!title);
  const openRepository = add.mutate;

  // Resizing across the breakpoint resets the inspector to that width's default.
  useEffect(() => setInspector(null), [wide]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.metaKey || e.altKey || e.ctrlKey) return;
      const key = e.key.toLowerCase();
      if (dialog === "settings" || dialog === "guide" || document.querySelector(".confirmation[open]"))
        return;
      if (key === ",") {
        e.preventDefault();
        if (!docked) setNavigation(false);
        if (!wide) setInspector(false);
        setDialog("settings");
        return;
      }
      if (document.querySelector("dialog[open]")) {
        if (key === "b" && !docked && showNav) {
          e.preventDefault();
          setNavigation(false);
          return;
        }
        if (key !== "k" && key !== "\\") return;
        if (!docked) setNavigation(false);
        if (!wide) setInspector(false);
        if (key === "\\") {
          e.preventDefault();
          return;
        }
      }
      if (key === "k") {
        e.preventDefault();
        setDialog(dialog === "commands" ? null : "commands");
      } else if (dialog) {
        return;
      } else if (key === "b") {
        e.preventDefault();
        setNavigation(!showNav);
      } else if (!connected) {
        return;
      } else if (key === "n" && project) {
        e.preventDefault();
        setView({ kind: "new" });
      } else if (key === "o") {
        e.preventDefault();
        openRepository();
      } else if ((key === "1" || key === "2" || key === "3" || key === "4") && project) {
        e.preventDefault();
        setView({ kind: ({ 1: "changes", 2: "pulls", 3: "usage", 4: "project" } as const)[key] });
      } else if (key === "\\" && project) {
        e.preventDefault();
        setInspector(!inspectorOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [connected, project, inspectorOpen, openRepository, docked, wide, dialog, showNav]);

  const dismissDrawer = () => {
    if (!docked) setNavigation(false);
  };
  const workspace = {
    wide,
    inspectorOpen,
    onOpenInspector: () => setInspector(true),
    onCloseInspector: () => setInspector(false),
    onChanges: () => setView({ kind: "changes" }),
    onStarted: (id: number) => {
      if (!wide) setInspector(false);
      setView({ kind: "run", id });
    },
  };

  return (
    <PreferencesContext.Provider value={preferences.values}>
      <div
        className="flex h-full"
        data-reading={preferences.values.text}
        data-reduce={preferences.values.reducedMotion}
      >
        <Panel side="navigation" docked={docked} open={showNav} onClose={() => setNavigation(false)}>
          <Sidebar
            key={project?.root}
            runError={runs.error}
            retryRuns={() => void runs.refetch()}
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
            onView={(v) => {
              setView(v);
              dismissDrawer();
            }}
          />
        </Panel>
        <main className="flex min-w-0 flex-1 flex-col bg-surface">
          <header
            data-tauri-drag-region
            className={`toolbar flex h-12 shrink-0 items-center gap-3 border-b border-line px-4 ${showNav && docked ? "" : "pl-21"}`}
          >
            <button
              aria-label="Toggle navigation"
              aria-pressed={showNav}
              title="Toggle navigation"
              onClick={() => setNavigation(!showNav)}
            >
              <PanelLeft size={17} />
            </button>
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
                aria-label="Commands"
                onClick={() => setDialog("commands")}
                className="flex h-7 items-center gap-2 rounded-[7px] px-2 text-[12px] text-faint hover:bg-sunken hover:text-ink"
              >
                <Search size={14} />{" "}
                <span className="command-title">
                  Commands <Kbd>⌘K</Kbd>
                </span>
              </button>
              <button
                title="Switch light and dark themes"
                aria-label="Switch light and dark themes"
                onClick={() => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark")}
              >
                <Sun size={16} className="show-dark" />
                <Moon size={16} className="show-light" />
              </button>
              <button title="Settings (⌘,)" aria-label="Settings" onClick={() => setDialog("settings")}>
                <Settings2 size={17} />
              </button>
              {connected && project && hasInspector && (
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
                  <PanelRight size={17} />
                </button>
              )}
            </div>
          </header>
          {!connected ? (
            <CoreGate status={status} init={init} />
          ) : projects.isPending ? (
            <div className="m-auto text-muted" role="status">
              Loading projects…
            </div>
          ) : projects.isError && !projects.data ? (
            <div className="m-auto max-w-md p-6">
              <ErrorNote error={projects.error} />
              <Button className="mt-4" onClick={() => void projects.refetch()}>
                Retry loading projects
              </Button>
            </div>
          ) : project === null ? (
            <Welcome
              onGuide={() => setDialog("guide")}
              onOpen={() => add.mutate()}
              pending={add.isPending}
              error={add.error}
            />
          ) : view.kind === "new" ? (
            <Composer
              onGuide={() => setDialog("guide")}
              drafts={drafts}
              key={project.root}
              project={project}
              {...workspace}
            />
          ) : view.kind === "changes" ? (
            <ChangesView
              key={project.root}
              project={project}
              drafts={messages}
              onOpenRun={(id) => setView({ kind: "run", id })}
            />
          ) : view.kind === "pulls" ? (
            <PullsView
              key={project.root}
              project={project}
              onChanges={workspace.onChanges}
              onTask={(text) => {
                // An unfinished request stays; the new task goes below it.
                const kept = drafts.get(project.root)?.trim();
                drafts.set(project.root, kept ? `${kept}\n\n${text}` : text);
                setView({ kind: "new" });
              }}
            />
          ) : view.kind === "project" ? (
            <ProjectView
              key={project.root}
              project={project}
              onRemoved={() => {
                void client.invalidateQueries({ queryKey: keys.projects });
                const next = projects.data?.findLast((p) => p.root !== project.root);
                if (next) openProject(next);
                else setView({ kind: "new" });
              }}
            />
          ) : view.kind === "usage" ? (
            <UsageView
              project={project}
              projects={projects.data ?? []}
              onOpenRun={(owner, id) => {
                if (owner.root !== project.root) openProject(owner);
                setView({ kind: "run", id });
              }}
            />
          ) : (
            <RunPanel key={`${project.root}#${view.id}`} project={project} runId={view.id} {...workspace} />
          )}
        </main>
        {dialog === "guide" && (
          <Guide
            onClose={() => setDialog(null)}
            onOpen={connected && !project ? openRepository : undefined}
          />
        )}
        {dialog === "settings" && (
          <Settings
            preferences={{ ...preferences, error: preferences.error || themeError }}
            theme={theme}
            setTheme={setTheme}
            core={connected ? init.data : undefined}
            project={connected ? project : null}
            onClose={() => setDialog(null)}
          />
        )}
        {palette && (
          <Suspense fallback={null}>
            <Palette
              connected={connected}
              open={palette}
              onOpenChange={(open) => setDialog(open ? "commands" : null)}
              projects={projects.data ?? []}
              project={connected ? project : null}
              runs={runs.data ?? []}
              theme={theme}
              actions={{
                guide: () => setDialog("guide"),
                settings: () => setDialog("settings"),
                newTask: () => setView({ kind: "new" }),
                changes: () => setView({ kind: "changes" }),
                pulls: () => setView({ kind: "pulls" }),
                usage: () => setView({ kind: "usage" }),
                project: () => setView({ kind: "project" }),
                openRepository: () => add.mutate(),
                toggleInspector: () => setInspector(!inspectorOpen),
                setTheme,
                openProject,
                openRun: (id, owner) => {
                  if (owner && owner.root !== project?.root) openProject(owner);
                  setView({ kind: "run", id });
                },
              }}
            />
          </Suspense>
        )}
      </div>
    </PreferencesContext.Provider>
  );
}
