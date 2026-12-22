import {
  BookMarked,
  BookOpen,
  ChartColumn,
  FileDiff,
  GitPullRequest,
  Settings2,
  Search,
  SquarePen,
  FolderOpen,
  PanelRight,
  Moon,
  Sun,
  Monitor,
} from "lucide-react";
import { Command } from "cmdk";
import { useDeferredValue, useState, type ReactNode } from "react";
import { tildify } from "../core/paths";
import type { Project, RunView } from "../core/protocol";
import { statusLabel, statusTone } from "../core/runs";
import { Dot, Kbd } from "../ui/kit";
import { useRunSearch } from "./core";
import type { ThemePref } from "./theme";

export interface PaletteActions {
  guide: () => void;
  settings: () => void;
  newTask: () => void;
  changes: () => void;
  pulls: () => void;
  usage: () => void;
  project: () => void;
  openRepository: () => void;
  toggleInspector: () => void;
  setTheme: (t: ThemePref) => void;
  openProject: (p: Project) => void;
  openRun: (id: number, owner?: Project) => void;
}

/** ⌘K: every action and destination in the app, by keyboard. */
export default function Palette({
  connected,
  open,
  onOpenChange,
  projects,
  project,
  runs,
  theme,
  actions,
}: {
  connected: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projects: Project[];
  project: Project | null;
  runs: RunView[];
  theme: ThemePref;
  actions: PaletteActions;
}) {
  const run = (f: () => void) => () => {
    onOpenChange(false);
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
      open={open}
      onOpenChange={onOpenChange}
      label="Command menu"
      overlayClassName="veil fixed inset-0 z-40"
      contentClassName="command-surface rise fixed top-[14vh] left-1/2 z-50 w-[min(600px,92vw)] -translate-x-1/2 overflow-hidden rounded-[11px] border border-line bg-raised shadow-pop"
    >
      <div className="flex items-center gap-3 border-b border-line px-4">
        <Search size={17} className="text-faint" />
        <Command.Input
          autoFocus
          value={search}
          onValueChange={setSearch}
          placeholder="Search actions, projects, runs…"
          className="h-12 flex-1 bg-transparent text-[14px] outline-none placeholder:text-faint"
        />
        <Kbd>esc</Kbd>
      </div>
      <Command.List className="max-h-[min(420px,60vh)] overflow-y-auto p-1.5 [&_[cmdk-group-heading]]:eyebrow [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-2.5 [&_[cmdk-group-heading]]:pb-1">
        <Command.Empty className="px-3 py-6 text-center text-[12.5px] text-faint">
          Nothing matches.
        </Command.Empty>
        {connected && (
          <Command.Group heading="Actions">
            {project && (
              <Item onSelect={run(actions.newTask)} shortcut="⌘N">
                <SquarePen size={16} /> <span className="truncate">New task in {project.name}</span>
              </Item>
            )}
            <Item onSelect={run(actions.openRepository)} shortcut="⌘O">
              <FolderOpen size={16} /> Open a repository…
            </Item>
            {project && (
              <Item onSelect={run(actions.changes)} shortcut="⌘1">
                <FileDiff size={16} /> Changes
              </Item>
            )}
            {project && (
              <Item onSelect={run(actions.pulls)} shortcut="⌘2">
                <GitPullRequest size={16} /> Pull requests
              </Item>
            )}
            {project && (
              <Item onSelect={run(actions.usage)} shortcut="⌘3">
                <ChartColumn size={16} /> Usage
              </Item>
            )}
            {project && (
              <Item
                onSelect={run(actions.project)}
                shortcut="⌘4"
                keywords={["memory", "facts", "permissions", "trust", "setup", "checks"]}
              >
                <BookMarked size={16} /> Project memory, permissions, setup
              </Item>
            )}
            {project && (
              <Item onSelect={run(actions.toggleInspector)} shortcut="⌘\">
                <PanelRight size={16} /> Toggle the inspector
              </Item>
            )}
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
                <Dot tone={r.closed ? "neutral" : statusTone(r)} />
                <span className="font-mono text-[11px] text-faint">#{r.id}</span>
                <span className="truncate">{r.intent ?? "Run"}</span>
                <span className="ml-auto shrink-0 text-[11px] text-faint">{statusLabel(r)}</span>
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
                <Dot tone={r.closed ? "neutral" : statusTone(r)} />
                <span className="font-mono text-[11px] text-faint">#{r.id}</span>
                <span className="truncate">{r.intent ?? "Run"}</span>
                <span className="ml-auto shrink-0 text-[11px] text-faint">{owner.name}</span>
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
                <span className="ml-auto truncate font-mono text-[11px] text-faint">{tildify(p.root)}</span>
              </Item>
            ))}
          </Command.Group>
        )}
        <Command.Group heading="JAMNIK">
          <Item onSelect={run(actions.guide)}>
            <BookOpen size={16} />
            How JAMNIK works
          </Item>
          <Item onSelect={run(actions.settings)} shortcut="⌘,">
            <Settings2 size={16} />
            Settings
          </Item>
          {(["system", "light", "dark"] as const).map((t) => (
            <Item key={t} value={`theme ${t}`} onSelect={run(() => actions.setTheme(t))}>
              {t === "system" ? <Monitor size={16} /> : t === "dark" ? <Moon size={16} /> : <Sun size={16} />}
              {t === "system" ? "Match the system" : t === "light" ? "Light" : "Dark"}
              {theme === t && <span className="ml-auto text-[11px] text-faint">current</span>}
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
      className="flex h-9 items-center gap-2.5 rounded-[8px] px-2.5 text-[13px] text-muted data-[selected=true]:bg-sunken data-[selected=true]:text-ink"
    >
      {children}
      {shortcut && (
        <span className="ml-auto">
          <Kbd>{shortcut}</Kbd>
        </span>
      )}
    </Command.Item>
  );
}
