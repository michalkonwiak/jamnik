import { useState } from "react";
import { Button, Dog, Empty, Kbd, Segmented, Switch } from "../ui/kit";
import { Stretch } from "../ui/Stretch";
import { useWide } from "./layout";
import { ModelSettings } from "./ModelSettings";
import { Modal } from "../ui/Modal";
import type { ThemePref } from "./theme";
import { useEditors } from "./OpenFile";
import { defaults, type usePreferences } from "./preferences";
import type { Project, Initialized } from "../core/protocol";
import { tildify } from "../core/paths";

const tabs = ["Appearance", "Models", "Runs", "Shortcuts", "System"] as const;
export type SettingsTab = (typeof tabs)[number];
const shortcuts = [
  ["New task", "⌘N"],
  ["Compile the request", "⌘↵"],
  ["Start the run", "⌘⇧↵"],
  ["Search and commands", "⌘K"],
  ["Work", "⌘1"],
  ["Changes", "⌘2"],
  ["Pull requests", "⌘3"],
  ["Usage", "⌘4"],
  ["Project", "⌘5"],
  ["Show or hide the terminal", "⌘J"],
  ["Show or hide runs", "⌘B"],
  ["Show or hide details", "⌘\\"],
  ["Move in a list", "↑ ↓"],
  ["Open repository", "⌘O"],
  ["Settings", "⌘,"],
];
const themes = [
  ["system", "System"],
  ["light", "Light"],
  ["dark", "Dark"],
] as const;

export function Settings({
  theme,
  setTheme,
  preferences,
  project,
  core,
  initial = "Appearance",
  onClose,
}: {
  theme: ThemePref;
  setTheme: (theme: ThemePref) => void;
  preferences: ReturnType<typeof usePreferences>;
  project: Project | null;
  core?: Initialized;
  initial?: SettingsTab;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<SettingsTab>(initial);
  const { values, update, error } = preferences;
  const wide = useWide(680);
  return (
    <Modal title="Settings" className="settings" onClose={onClose}>
      <div className="settings-layout">
        <nav aria-label="Settings sections" className="relative flex flex-col max-[679px]:flex-row max-[679px]:px-3">
          <Stretch key={String(wide)} at={tab} axis={wide ? "y" : "x"} className={wide ? "left-0 w-[3px] bg-signal" : "bottom-0 h-[3px] bg-signal"} />
          {tabs.map((name) => (
            <button
              key={name}
              type="button"
              data-stretch={name}
              aria-current={tab === name ? "page" : undefined}
              onClick={() => setTab(name)}
              className="h-9 min-w-0 px-6 text-left text-[13.5px] font-medium text-muted transition-colors duration-100 hover:text-ink focus-visible:-outline-offset-3 aria-current:text-ink max-[679px]:px-2.5"
            >
              {name}
            </button>
          ))}
        </nav>
        <section key={tab} className="rise min-w-0 overflow-y-auto px-6 pt-2 pb-8">
          {tab === "Appearance" && (
            <>
              <h3>Theme</h3>
              <div className="grid grid-cols-3 gap-3" role="group" aria-label="Theme">
                {themes.map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className="theme-option"
                    aria-pressed={theme === id}
                    onClick={() => setTheme(id)}
                  >
                    <span className={`theme-sample ${id}`} aria-hidden>
                      <Dog height={26} reach={theme === id ? 96 : 52} />
                    </span>
                    {label}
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
                <p>Changes the text you write, spec text, and agent output.</p>
              </div>
              {core && <EditorChoice chosen={values.editor} onChange={(editor) => update({ editor })} />}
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
          {tab === "Models" &&
            (core ? <ModelSettings project={project} /> : <Empty>Connect to JAMNIK Core first.</Empty>)}
          {tab === "Runs" && (
            <>
              <div>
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
              <div className="setting-row">
                <Switch
                  label="Bounce the Dock icon when a run ends"
                  checked={values.attention}
                  onChange={(attention) => update({ attention })}
                />
                <p>Once, and only while another app is in front.</p>
              </div>
              <Button
                variant="ghost"
                className="mt-5"
                onClick={() =>
                  update({ review: defaults.review, rounds: defaults.rounds, attention: defaults.attention })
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
                    className="flex items-center justify-between gap-4 py-1.5 text-[13px]"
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
          {tab === "System" && <System core={core} />}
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

/** Which editor opens the files JAMNIK shows. */
function EditorChoice({ chosen, onChange }: { chosen: string | null; onChange: (id: string | null) => void }) {
  const editors = useEditors();
  if (!editors.data) return null;
  const gone = chosen !== null && !editors.data.some((e) => e.id === chosen);
  return (
    <div className="setting-row">
      <h3>Editor</h3>
      {editors.data.length ? (
        <select
          aria-label="Editor"
          className="field h-9 !text-[13px]"
          value={chosen ?? editors.data[0]!.id}
          onChange={(e) => onChange(e.target.value)}
        >
          {gone && <option value={chosen}>{chosen}, not installed</option>}
          {editors.data.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name}
            </option>
          ))}
        </select>
      ) : (
        <p>JAMNIK found no editor it knows. Paths can still be copied.</p>
      )}
      <p>Opens files from diffs and answers.</p>
    </div>
  );
}

function System({ core }: { core?: Initialized }) {
  return (
    <>
      <h3>JAMNIK Core</h3>
      <div className="text-[13px] text-muted">
        {core ? `v${core.core_version}, protocol ${core.protocol}` : "Disconnected"}
      </div>
      {core && (
        <div className="setting-row">
          <h3>Your data</h3>
          <p className="selectable break-all">{tildify(core.data_dir)}</p>
        </div>
      )}
    </>
  );
}
