import { useState } from "react";
import {
  Check,
  Keyboard,
  Monitor,
  Moon,
  Palette,
  RefreshCw,
  SlidersHorizontal,
  Sun,
  Activity,
} from "lucide-react";
import { Button, Dot, ErrorNote, Kbd, Segmented, Switch } from "../ui/kit";
import { Modal } from "../ui/Modal";
import type { ThemePref } from "./theme";
import { defaults, type usePreferences } from "./preferences";
import type { Project, Initialized } from "../core/protocol";
import { useDoctor } from "./core";
import { tildify } from "../core/paths";

const tabs = [
  ["Appearance", Palette],
  ["Runs", SlidersHorizontal],
  ["Shortcuts", Keyboard],
  ["System", Activity],
] as const;
const shortcuts = [
  ["Settings", "⌘,"],
  ["Command menu", "⌘K"],
  ["Open repository", "⌘O"],
  ["New task", "⌘N"],
  ["Toggle navigation", "⌘B"],
  ["Toggle inspector", "⌘\\"],
  ["Compile in editor", "⌘↵"],
  ["Start in editor", "⌘⇧↵"],
  ["Dismiss dialog", "Esc"],
];
const themes = [
  ["system", "System", Monitor],
  ["light", "Light", Sun],
  ["dark", "Dark", Moon],
] as const;

export function Settings({
  theme,
  setTheme,
  preferences,
  project,
  core,
  onClose,
}: {
  theme: ThemePref;
  setTheme: (theme: ThemePref) => void;
  preferences: ReturnType<typeof usePreferences>;
  project: Project | null;
  core?: Initialized;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<(typeof tabs)[number][0]>("Appearance");
  const { values, update, error } = preferences;
  return (
    <Modal title="Settings" className="settings" onClose={onClose}>
      <div className="settings-layout">
        <nav aria-label="Settings sections">
          {tabs.map(([name, Icon]) => (
            <button key={name} aria-current={tab === name ? "page" : undefined} onClick={() => setTab(name)}>
              <Icon size={16} />
              {name}
            </button>
          ))}
        </nav>
        <section key={tab} className="rise min-w-0 overflow-y-auto p-6">
          {tab === "Appearance" && (
            <>
              <h3>Theme</h3>
              <div className="grid grid-cols-3 gap-3" role="group" aria-label="Theme">
                {themes.map(([id, label, Icon]) => (
                  <button
                    key={id}
                    className="theme-option"
                    aria-pressed={theme === id}
                    onClick={() => setTheme(id)}
                  >
                    <span className={`theme-sample ${id}`} aria-hidden>
                      <i />
                      <i />
                      <i />
                    </span>
                    <span className="flex items-center gap-1.5">
                      <Icon size={14} />
                      {label}
                      {theme === id && <Check size={14} className="ml-auto" />}
                    </span>
                  </button>
                ))}
              </div>
              <div className="setting-row">
                <h3>Reading size</h3>
                <Segmented
                  label="Reading size"
                  value={values.text}
                  onChange={(text) => update({ text })}
                  options={[
                    { value: "standard", label: "Standard" },
                    { value: "large", label: "Large" },
                  ]}
                />
                <p>Changes the editor, spec text, and agent output.</p>
              </div>
              <div className="setting-row">
                <Switch
                  label="Reduce motion"
                  checked={values.reducedMotion}
                  onChange={(reducedMotion) => update({ reducedMotion })}
                />
                <p>JAMNIK also respects Reduce Motion in macOS.</p>
              </div>
              <div className="setting-row">
                <Switch
                  label="Wrap long lines in output"
                  checked={values.wrap}
                  onChange={(wrap) => update({ wrap })}
                />
              </div>
              <Button
                variant="ghost"
                className="mt-4"
                onClick={() => {
                  setTheme("system");
                  update({ text: defaults.text, reducedMotion: false, wrap: true });
                }}
              >
                Reset appearance
              </Button>
            </>
          )}
          {tab === "Runs" && (
            <>
              <h3>Preferred agent</h3>
              <Segmented
                label="Preferred agent"
                value={values.agent}
                onChange={(agent) => update({ agent })}
                options={[
                  { value: "auto", label: "Automatic" },
                  { value: "claude", label: "Claude Code" },
                  { value: "codex", label: "Codex" },
                ]}
              />
              <p>Automatic uses the first available agent. You can override this choice in Run settings.</p>
              <div className="setting-row">
                <Switch
                  label="Review the diff after a run"
                  checked={values.review}
                  onChange={(review) => update({ review })}
                />
                <p>Core decides when a review is needed. Reviews use your agent quota.</p>
              </div>
              <div className="setting-row">
                <h3>Maximum fix rounds</h3>
                <Segmented
                  label="Maximum fix rounds"
                  value={String(values.rounds)}
                  onChange={(n) => update({ rounds: Number(n) })}
                  options={Array.from({ length: 6 }, (_, i) => ({ value: String(i), label: String(i) }))}
                />
                <p>
                  Choose 0 to skip automatic fixes after verification. Active runs keep their current limits.
                </p>
              </div>
              <Button
                variant="ghost"
                className="mt-5"
                onClick={() =>
                  update({ agent: defaults.agent, review: defaults.review, rounds: defaults.rounds })
                }
              >
                Reset run defaults
              </Button>
            </>
          )}
          {tab === "Shortcuts" && (
            <>
              <h3>Keyboard shortcuts</h3>
              <dl>
                {shortcuts.map(([name, key]) => (
                  <div
                    key={name}
                    className="flex items-center justify-between gap-4 border-b border-line py-2.5"
                  >
                    <dt>{name}</dt>
                    <dd>
                      <Kbd>{key}</Kbd>
                    </dd>
                  </div>
                ))}
              </dl>
            </>
          )}
          {tab === "System" && <System project={project} core={core} />}
          {error && (
            <div role="alert" className="mt-3 text-refuted">
              Could not save preferences. Changes apply to this window only.
            </div>
          )}
        </section>
      </div>
    </Modal>
  );
}

function System({ core, project }: { core?: Initialized; project: Project | null }) {
  const doctor = useDoctor(project?.root ?? null);
  return (
    <>
      <h3>JAMNIK Core</h3>
      <div className="font-mono text-xs">
        {core ? `v${core.core_version} · Protocol ${core.protocol}` : "Disconnected"}
      </div>
      {project && (
        <div className="setting-row">
          <div className="flex items-center justify-between">
            <h3>Project checks</h3>
            <Button onClick={() => void doctor.refetch()} disabled={doctor.isFetching}>
              <RefreshCw size={13} />
              {doctor.isFetching ? "Checking…" : "Check again"}
            </Button>
          </div>
          <p className="selectable break-all">{tildify(project.root)}</p>
          <ErrorNote error={doctor.error} />
          {doctor.data?.map((f) => (
            <div key={f.name} className="mt-4">
              <div className="flex items-center gap-2 font-medium">
                <Dot tone={f.level === "ok" ? "confirmed" : f.level === "fail" ? "refuted" : "running"} />
                {f.name}
                <span className="ml-auto text-xs text-faint">{f.level}</span>
              </div>
              <p className="selectable wrap-anywhere">{f.detail}</p>
              {f.fix && <code className="selectable block wrap-anywhere text-xs">{f.fix}</code>}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
