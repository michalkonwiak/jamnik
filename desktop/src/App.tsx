import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getCurrentWindow, UserAttentionType } from "@tauri-apps/api/window";
import { Activity, lazy, type ReactNode, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { pickProject } from "./app/actions";
import { ChangesView } from "./app/ChangesView";
import { type Basis, Composer, type Draft } from "./app/Composer";
import { CoreGate } from "./app/CoreGate";
import { keys, useCoreStatus, useInitialize, useRunEvents, useRuns } from "./app/core";
import { Guide } from "./app/Guide";
import { Header, type Stage, STAGES } from "./app/Header";
import { arriving, DOCKED, Panel, useWide } from "./app/layout";
import { Notice } from "./app/Notice";
import { PreferencesContext, UpdatePreferences, usePreferences } from "./app/preferences";
import { ProjectView } from "./app/ProjectView";
import { PullsView } from "./app/PullsView";
import { RunPanel } from "./app/RunPanel";
import { Runs } from "./app/Runs";
import { Settings } from "./app/Settings";
import { Drafts, readLocal, saveLocal } from "./app/storage";
import { OpenTerminal, Terminals, useTerminals } from "./app/Terminals";
import { useTheme } from "./app/theme";
import { UsageView } from "./app/UsageView";
import { Welcome } from "./app/Welcome";
import { call, inDesktop } from "./core/client";
import { setHome } from "./core/paths";
import { type Mode, PROTOCOL, type Project, type RunView } from "./core/protocol";
import { Button, Callout, ErrorNote, Inching } from "./ui/kit";

const Palette = lazy(() => import("./app/Palette"));
const LAST_PROJECT = "jamnik.project";
const position = (s: Stage) => STAGES.findIndex((x) => x.stage === s);

export function App() {
  const client = useQueryClient();
  const status = useCoreStatus();
  const ready = status?.state === "ready";
  const init = useInitialize(ready);
  if (init.data) setHome(init.data.home);
  const [theme, setTheme, themeError] = useTheme();
  const preferences = usePreferences();
  const [dialog, setDialog] = useState<"settings" | "commands" | "guide" | null>(null);
  const [drafts] = useState(() => new Drafts<Draft>("jamnik.drafts"));
  const [messages] = useState(() => new Drafts<string>("jamnik.messages"));
  const wide = useWide();
  const docked = useWide(DOCKED);
  const [navigation, setNavigation] = useState<boolean | null>(null);
  const [inspector, setInspector] = useState<boolean | null>(null);
  // Crossing a breakpoint resets a pane to that width's default.
  useEffect(() => setNavigation(null), [docked]);
  useEffect(() => setInspector(null), [wide]);
  const showNav = navigation ?? docked;
  const inspectorOpen = inspector ?? wide;

  // A major protocol change means this app and Core disagree on the contract.
  const compatible = init.data?.protocol.split(".")[0] === PROTOCOL.split(".")[0];
  const connected = ready && init.isSuccess && compatible;

  // Core started again, after a crash or an update: what happened meanwhile sent no event here.
  const connections = useRef(0);
  useEffect(() => {
    if (connected && connections.current++ > 0) void client.invalidateQueries();
  }, [connected, client]);

  const projects = useQuery({
    queryKey: keys.projects,
    queryFn: () => call("projects.list", {}),
    enabled: connected,
  });
  // The open project survives a restart; with nothing remembered, the newest one opens.
  const [root, setRoot] = useState<string | null>(() => readLocal(LAST_PROJECT));
  const project = projects.data?.find((p) => p.root === root) ?? projects.data?.at(-1) ?? null;
  const at = project?.root ?? "";
  const runs = useRuns(connected && project ? project.root : null);
  const terminals = useTerminals(connected ? project : null);

  const [stage, setStage] = useState<Stage>("work");
  const [side, setSide] = useState(0);
  // A view is built when it is first opened and then kept, with its scroll and its choices.
  const [visited, setVisited] = useState<ReadonlySet<Stage>>(() => new Set(["work"]));
  // Each project remembers its open run; null is the new task.
  const [opened, setOpened] = useState<Record<string, number | null>>({});
  const run = opened[at] ?? null;
  // Counts up when the composer has to start again from its draft.
  const [fresh, setFresh] = useState(0);
  const [notice, setNotice] = useState<RunView | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);

  const go = (next: Stage) => {
    if (next === stage) return;
    setSide(Math.sign(position(next) - position(stage)));
    setVisited((v) => (v.has(next) ? v : new Set(v).add(next)));
    setStage(next);
  };
  const openRun = (id: number | null, owner = at) => {
    setOpened((o) => ({ ...o, [owner]: id }));
    if (!docked) setNavigation(false);
    if (notice?.id === id) setNotice(null);
    go("work");
  };
  const openProject = (p: Project) => {
    setRoot(p.root);
    saveLocal(LAST_PROJECT, p.root);
  };
  /** Put a request in the composer. An unfinished one stays; the new one goes below it. */
  const request = (text: string, mode: Mode | null = null, basis?: Basis) => {
    const kept = drafts.get(at)?.text.trim();
    drafts.set(at, { text: kept ? `${kept}\n\n${text}` : text, mode, basis });
    setFresh((n) => n + 1);
    openRun(null);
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

  useRunEvents(ready, (ended) => {
    const watching = stage === "work" && ended.repo === at && ended.id === run;
    if (!watching) setNotice(ended);
    if (preferences.values.attention && inDesktop && !document.hasFocus())
      void getCurrentWindow()
        .requestUserAttention(UserAttentionType.Informational)
        .catch(() => console.warn("Dock attention unavailable"));
  });

  const working = !!project && stage === "work";
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.metaKey || e.altKey || e.ctrlKey) return;
      const key = e.key.toLowerCase();
      if (dialog === "settings" || dialog === "guide" || document.querySelector(".confirmation[open]")) return;
      const drawer = document.querySelector("dialog.drawer[open]");
      const closeDrawers = () => {
        if (!docked) setNavigation(false);
        if (!wide) setInspector(false);
      };
      const does: Record<string, (() => void) | false> = {
        ",": () => {
          closeDrawers();
          setDialog("settings");
        },
        k: () => {
          closeDrawers();
          setDialog(dialog === "commands" ? null : "commands");
        },
        b: working && !dialog && (() => setNavigation(!showNav)),
        "\\": working && !dialog && (() => setInspector(!inspectorOpen)),
        j: !!project && !dialog && !drawer && (() => terminals.toggle()),
        n: !!project && !dialog && !drawer && (() => openRun(null)),
        o: connected && !dialog && !drawer && (() => openRepository()),
      };
      STAGES.forEach(({ stage: s }, i) => {
        does[String(i + 1)] = !!project && !dialog && !drawer && (() => go(s));
      });
      const act = does[key];
      if (!act) return;
      e.preventDefault();
      act();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const panes = {
    wide,
    inspectorOpen,
    onOpenInspector: () => setInspector(true),
    onCloseInspector: () => setInspector(false),
  };
  const place = (s: Stage, view: (p: Project) => ReactNode) =>
    project &&
    visited.has(s) && (
      <Activity key={s} mode={stage === s ? "visible" : "hidden"}>
        <div className="arrive flex min-h-0 min-w-0 flex-1" style={arriving(side)}>
          {view(project)}
        </div>
      </Activity>
    );

  return (
    <PreferencesContext.Provider value={preferences.values}>
    <UpdatePreferences.Provider value={preferences.update}>
    <OpenTerminal.Provider value={terminals.open}>
      <div
        className="flex h-full flex-col"
        data-reading={preferences.values.text}
        data-reduce={preferences.values.reducedMotion}
      >
        <Header
          project={connected ? project : null}
          projects={projects.data ?? []}
          stage={stage}
          onStage={go}
          onProject={openProject}
          onAdd={() => openRepository()}
          working={runs.data?.some((r) => r.status === "running" && !r.interrupted) ?? false}
          panes={
            connected && working
              ? {
                  runs: showNav,
                  onRuns: () => setNavigation(!showNav),
                  inspector: inspectorOpen,
                  onInspector: () => setInspector(!inspectorOpen),
                }
              : null
          }
          terminal={connected && project ? { shown: terminals.shown, onToggle: terminals.toggle } : null}
          onCommands={() => setDialog("commands")}
          onSettings={() => setDialog("settings")}
        />
        <main className="page">
          {!connected ? (
            <CoreGate status={status} init={init} />
          ) : projects.isPending ? (
            <Inching label="Loading projects…" className="m-auto" />
          ) : projects.isError && !projects.data ? (
            <div className="m-auto flex max-w-md flex-col items-start gap-4 p-6">
              <ErrorNote error={projects.error} />
              <Button onClick={() => void projects.refetch()}>Retry loading projects</Button>
            </div>
          ) : project === null ? (
            <Welcome
              onGuide={() => setDialog("guide")}
              onOpen={() => openRepository()}
              pending={add.isPending}
              error={add.error}
            />
          ) : (
            <>
              {place("work", (p) => (
                <>
                  <Panel side="navigation" docked={docked} open={showNav} onClose={() => setNavigation(false)}>
                    <Runs key={p.root} project={p} runs={runs} open={run} onOpen={openRun} onReuse={request} />
                  </Panel>
                  <Activity mode={run === null ? "visible" : "hidden"}>
                    <Composer
                      key={`${p.root} ${fresh}`}
                      project={p}
                      drafts={drafts}
                      onGuide={() => setDialog("guide")}
                      onStarted={(id) => {
                        if (!wide) setInspector(false);
                        setFresh((n) => n + 1);
                        openRun(id);
                      }}
                      {...panes}
                    />
                  </Activity>
                  {run !== null && (
                    <RunPanel
                      key={`${p.root}#${run}`}
                      project={p}
                      runId={run}
                      onStarted={openRun}
                      onChanges={() => go("changes")}
                      onTask={request}
                      {...panes}
                    />
                  )}
                </>
              ))}
              {place("changes", (p) => (
                <ChangesView key={p.root} project={p} drafts={messages} onOpenRun={openRun} />
              ))}
              {place("pulls", (p) => (
                <PullsView key={p.root} project={p} onChanges={() => go("changes")} onTask={request} />
              ))}
              {place("usage", (p) => (
                <UsageView
                  project={p}
                  projects={projects.data ?? []}
                  onOpenRun={(owner, id) => {
                    openProject(owner);
                    openRun(id, owner.root);
                  }}
                />
              ))}
              {place("project", (p) => (
                <ProjectView
                  key={p.root}
                  project={p}
                  onRemoved={() => {
                    void client.invalidateQueries({ queryKey: keys.projects });
                    const next = projects.data?.findLast((x) => x.root !== p.root);
                    if (next) openProject(next);
                    go("work");
                  }}
                />
              ))}
            </>
          )}
        </main>
        <Terminals at={terminals} />
        {connected && add.error && project && (
          <div className="fixed inset-x-0 bottom-6 z-30 mx-auto w-fit max-w-lg shadow-pop">
            <Callout tone="refuted" actions={<Button onClick={() => add.reset()}>Dismiss</Button>}>
              {add.error.message}
            </Callout>
          </div>
        )}
        <Notice
          run={notice}
          onClose={closeNotice}
          onOpen={(r) => {
            const owner = projects.data?.find((p) => p.root === r.repo);
            if (owner) openProject(owner);
            openRun(r.id, r.repo);
          }}
        />
        {dialog === "guide" && (
          <Guide onClose={() => setDialog(null)} onOpen={connected && !project ? () => openRepository() : undefined} />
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
        {dialog === "commands" && (
          <Suspense fallback={null}>
            <Palette
              connected={connected}
              onClose={() => setDialog(null)}
              projects={projects.data ?? []}
              project={connected ? project : null}
              runs={runs.data ?? []}
              theme={theme}
              actions={{
                guide: () => setDialog("guide"),
                settings: () => setDialog("settings"),
                newTask: () => openRun(null),
                go,
                openRepository: () => openRepository(),
                toggleTerminal: terminals.toggle,
                toggleInspector: working ? () => setInspector(!inspectorOpen) : null,
                setTheme,
                openProject,
                openRun: (id, owner) => {
                  if (owner) openProject(owner);
                  openRun(id, owner?.root);
                },
              }}
            />
          </Suspense>
        )}
      </div>
    </OpenTerminal.Provider>
    </UpdatePreferences.Provider>
    </PreferencesContext.Provider>
  );
}
