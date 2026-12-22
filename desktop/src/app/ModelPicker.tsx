import { useState } from "react";
import { blocked, choiceLabel, effortsFor, validModel } from "../core/models";
import type { Choice, Provider } from "../core/protocol";
import { Button, Glyph, Inching, Inline, Segmented } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Trail } from "../ui/Stretch";

/** Provider, model, and reasoning effort for one role, from what the installed CLIs report. */
export function ModelPicker({
  label,
  value,
  providers,
  loading,
  offline = false,
  disabled,
  look = "field",
  onChange,
  footer,
}: {
  label: string;
  value: Choice;
  providers: Provider[] | undefined;
  loading: boolean;
  /** Compile can also run without a model. */
  offline?: boolean;
  disabled?: boolean;
  look?: "field" | "quiet";
  onChange: (choice: Choice) => void;
  footer?: (close: () => void) => React.ReactNode;
}) {
  const text = choiceLabel(value, providers);
  return (
    <Popover
      label={`${label}: ${text}`}
      disabled={disabled}
      triggerClass={`flex min-w-0 items-center gap-2.5 text-left text-[13px] disabled:opacity-50 ${
        look === "field"
          ? "field h-9 w-full"
          : "-ml-1 h-8 px-1 font-medium text-muted hover:text-ink"
      }`}
      trigger={
        <>
          <span className="truncate">{text}</span>
          <Glyph name="down" size={8} className="ml-auto text-faint" />
        </>
      }
    >
      {(close) => (
        <>
          <Choices value={value} providers={providers} loading={loading} offline={offline} onChange={onChange} />
          {footer?.(close)}
        </>
      )}
    </Popover>
  );
}

function Choices({
  value,
  providers,
  loading,
  offline,
  onChange,
}: {
  value: Choice;
  providers: Provider[] | undefined;
  loading: boolean;
  offline: boolean;
  onChange: (choice: Choice) => void;
}) {
  const provider = providers?.find((p) => p.name === value.provider);
  const listed = !value.model || provider?.models.some((m) => m.id === value.model);
  const [other, setOther] = useState(listed ? "" : (value.model ?? ""));
  const efforts = effortsFor(provider, value.model);
  const problem = blocked(provider);

  const pick = (model: string | null) => {
    const allowed = effortsFor(provider, model).some((e) => e.id === value.effort);
    onChange({ ...value, model, effort: allowed ? value.effort : null });
  };
  const names = [...(offline ? ["offline"] : []), "claude", "codex"] as Choice["provider"][];

  return (
    <div className="flex flex-col gap-4 p-4">
      <Segmented
        label="Provider"
        value={value.provider}
        onChange={(name) => {
          setOther("");
          onChange({ provider: name, model: null, effort: null });
        }}
        options={names.map((name) => ({
          value: name,
          label: name === "offline" ? "Offline" : name === "claude" ? "Claude Code" : "Codex",
        }))}
      />
      {loading && !providers && <Inching label="Asking the installed CLIs…" />}
      {problem && (
        <p role="status" className="selectable text-[12.5px] leading-relaxed text-running">
          <Inline text={problem} />
        </p>
      )}
      {value.provider === "offline" && (
        <p className="text-[12.5px] leading-relaxed text-muted">
          The plan is built on this Mac from your request and the repository. No tokens are used.
        </p>
      )}
      {provider?.installed && (
        <>
          <Trail className="-mx-4">
          <div role="radiogroup" aria-label="Model" className="flex flex-col">
            <Option
              checked={!value.model}
              onSelect={() => pick(null)}
              name="CLI default"
              note={provider.models.find((m) => m.is_default)?.name ?? "The CLI chooses"}
            />
            {provider.models.map((m) => (
              <Option
                key={m.id}
                checked={value.model === m.id}
                onSelect={() => pick(m.id)}
                name={m.name}
                note={m.description}
              />
            ))}
          </div>
          </Trail>
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (validModel(other)) pick(other);
            }}
          >
            <input
              aria-label="Other model name"
              placeholder="Other model name…"
              spellCheck={false}
              value={other}
              onChange={(e) => setOther(e.target.value.trim())}
              className="field h-8 flex-1 font-mono text-[11px]"
            />
            <Button type="submit" aria-label="Use this model" disabled={!validModel(other) || other === value.model}>
              Use
            </Button>
          </form>
          {efforts.length > 0 && (
            <div className="flex flex-col gap-2">
              <span className="text-[12px] text-faint">Reasoning effort</span>
              <div role="radiogroup" aria-label="Reasoning effort" className="flex flex-wrap gap-1">
                {[{ id: null, description: "The CLI chooses" }, ...efforts].map((e) => (
                  <button
                    key={e.id ?? "default"}
                    type="button"
                    role="radio"
                    aria-checked={value.effort === e.id}
                    title={e.description ?? undefined}
                    onClick={() => onChange({ ...value, effort: e.id })}
                    className="btn ghost !h-7 !px-2.5 aria-checked:!bg-accent-soft aria-checked:!text-ink"
                  >
                    {e.id ?? "default"}
                  </button>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Option({
  checked,
  onSelect,
  name,
  note,
}: {
  checked: boolean;
  onSelect: () => void;
  name: string;
  note: string | null;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={checked}
      onClick={onSelect}
      data-row
      className="grid grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2 text-left"
    >
      <Glyph name="check" className={`mt-1 ${checked ? "" : "invisible"}`} />
      <span className="min-w-0">
        <span className="block text-[13px] font-medium">{name}</span>
        {note && <span className="block text-[12px] leading-snug text-faint">{note}</span>}
      </span>
    </button>
  );
}
