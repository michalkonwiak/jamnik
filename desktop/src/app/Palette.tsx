import { Command } from "cmdk";
import { useDeferredValue, useState, type ReactNode } from "react";
import { tildify } from "../core/paths";
import type { Project, RunView } from "../core/protocol";
import { statusLabel, statusTone } from "../core/runs";
import { Glyph, Mark } from "../ui/kit";
import { useRunSearch } from "./core";
import { type Stage, STAGES } from "./Header";
import type { ThemePref } from "./theme";

export interface PaletteActions {
  guide: () => void;
  settings: () => void;
  newTask: () => void;
  go: (stage: Stage) => void;
  openRepository: () => void;
  toggleTerminal: () => void;
  /** Null where the view has no inspector. */
  toggleInspector: (() => void) | null;
  setTheme: (t: ThemePref) => void;
  openProject: (p: Project) => void;
  openRun: (id: number, owner?: Project) => void;
}

/** What else people call a stage. */
const ALSO: Partial<Record<Stage, string[]>> = {
  work: ["runs", "tasks", "agent"],
  changes: ["commit", "push", "diff", "history", "git"],
  pulls: ["review", "github", "ci"],
  usage: ["tokens", "cost", "limits", "analytics"],
  project: ["memory", "facts", "permissions", "trust", "setup", "checks"],
};

/** ⌘K: every action and destination in the app, by keyboard. */
export default function Palette({
  connected,
  onClose,
  projects,
  project,
  runs,
  theme,
  actions,
}: {
  connected: boolean;
  onClose: () => void;
  projects: Project[];
  project: Project | null;
  runs: RunView[];
  theme: ThemePref;
  actions: PaletteActions;
}) {
  const run = (f: () => void) => () => {
    onClose();
    f();
  };
  const [search, setSearch] = useState("");
  const text = useDeferredValue(search.trim());
  const found = useRunSearch(text, null, connected);
  const listed = new Set(runs.map((r) => r.id));
  const history =
    text.length > 1
      ? (found.data ?? []).flatMap((r) => {
          const owner = projects.find((p) => p.root === r.repo);
          return owner && !listed.has(r.id) ? [{ r, owner }] : [];
        })
      : [];
  return (
    <Command.Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      label="Command menu"
      overlayClassName="veil fixed inset-0 z-40"
      contentClassName="glass palette fixed inset-x-0 top-[12vh] z-50 mx-auto w-[min(620px,92vw)] overflow-hidden rounded-[4px] shadow-pop"
    >
      <div className="flex items-center gap-4 px-5">
        <Glyph name="search" size={16} className="text-faint" />
        <Command.Input
          autoFocus
          value={search}
          onValueChange={setSearch}
          placeholder="Go to, find a run, do something"
          className="h-15 flex-1 bg-transparent text-[17px] font-medium tracking-[-0.01em] placeholder:font-normal"
        />
      </div>
      <Command.List className="max-h-[min(440px,60vh)] overflow-y-auto border-t border-line pb-2">
        <Command.Empty className="px-5 py-8 text-[13px] text-faint">Nothing matches.</Command.Empty>
        {connected && (
          <Command.Group heading="Do">
            {project && (
              <Item onSelect={run(actions.newTask)} shortcut="⌘N">
                <span className="truncate">New task in {project.name}</span>
              </Item>
            )}
            <Item onSelect={run(actions.openRepository)} shortcut="⌘O">
              Open a repository…
            </Item>
            {project && (
              <Item onSelect={run(actions.toggleTerminal)} shortcut="⌘J" keywords={["shell", "console"]}>
                Show or hide the terminal
              </Item>
            )}
            {project && actions.toggleInspector && (
              <Item onSelect={run(actions.toggleInspector)} shortcut="⌘\">
                Toggle the inspector
              </Item>
            )}
          </Command.Group>
        )}
        {connected && project && (
          <Command.Group heading="Go to">
            {STAGES.map(({ stage, label }, i) => (
              <Item key={stage} onSelect={run(() => actions.go(stage))} shortcut={`⌘${i + 1}`} keywords={ALSO[stage]}>
                {label}
              </Item>
            ))}
          </Command.Group>
        )}
        {runs.length > 0 && (
          <Command.Group heading={`Runs in ${project?.name ?? ""}`}>
            {runs.map((r) => (
              <Item
                key={r.id}
                value={`run ${r.id} ${r.intent ?? ""} ${statusLabel(r)}`}
                onSelect={run(() => actions.openRun(r.id))}
              >
                <Mark tone={r.closed ? "neutral" : statusTone(r)} />
                                <span className="truncate">{r.intent ?? "Run"}</span>
                <span className="shrink-0 text-[12px] text-faint">#{r.id}</span>
                <span className="ml-auto shrink-0 text-[12px] text-faint">{statusLabel(r)}</span>
              </Item>
            ))}
          </Command.Group>
        )}
        {history.length > 0 && (
          <Command.Group heading="Earlier runs and other projects">
            {history.map(({ r, owner }) => (
              // Core matched these on the full request, which the row does not show.
              <Item
                key={r.id}
                value={`history ${r.id}`}
                keywords={[search]}
                onSelect={run(() => actions.openRun(r.id, owner))}
              >
                <Mark tone={r.closed ? "neutral" : statusTone(r)} />
                                <span className="truncate">{r.intent ?? "Run"}</span>
                <span className="shrink-0 text-[12px] text-faint">#{r.id}</span>
                <span className="ml-auto shrink-0 text-[12px] text-faint">{owner.name}</span>
              </Item>
            ))}
          </Command.Group>
        )}
        {projects.length > 1 && (
          <Command.Group heading="Projects">
            {projects.map((p) => (
              <Item
                key={p.root}
                value={`project ${p.name} ${p.root}`}
                onSelect={run(() => actions.openProject(p))}
              >
                <span className="truncate">{p.name}</span>
                <span className="ml-auto truncate text-[12px] text-faint">{tildify(p.root)}</span>
              </Item>
            ))}
          </Command.Group>
        )}
        <Command.Group heading="JAMNIK">
          <Item onSelect={run(actions.guide)}>How JAMNIK works</Item>
          <Item onSelect={run(actions.settings)} shortcut="⌘,">
            Settings
          </Item>
          {(["system", "light", "dark"] as const).map((t) => (
            <Item key={t} value={`theme ${t}`} onSelect={run(() => actions.setTheme(t))}>
              {t === "system" ? "Match the system" : t === "light" ? "Light" : "Dark"}
              {theme === t && <span className="ml-auto text-[12px] text-faint">current</span>}
            </Item>
          ))}
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}

function Item({
  children,
  onSelect,
  shortcut,
  value,
  keywords,
}: {
  children: ReactNode;
  onSelect: () => void;
  shortcut?: string;
  value?: string;
  keywords?: string[];
}) {
  return (
    <Command.Item
      value={value}
      keywords={keywords}
      onSelect={onSelect}
      className="mx-2 flex h-9 items-center gap-3 px-3 text-[13.5px]"
    >
      {children}
      {shortcut && (
        <kbd className="ml-auto font-sans text-[11.5px] text-faint">{shortcut}</kbd>
      )}
    </Command.Item>
  );
}
