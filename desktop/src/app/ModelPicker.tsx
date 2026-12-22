import { Check, ChevronDown, CornerDownLeft } from "lucide-react";
import { useState } from "react";
import { blocked, choiceLabel, effortsFor, validModel } from "../core/models";
import type { Choice, Provider } from "../core/protocol";
import { Empty, Inline, Segmented } from "../ui/kit";
import { Popover } from "../ui/Popover";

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
      triggerClass={`group flex min-w-0 items-center gap-1.5 rounded-[7px] text-left text-[12.5px] disabled:opacity-50 ${
        look === "field"
          ? "h-8 w-full border border-line-strong bg-raised px-2.5 hover:border-faint/60"
          : "h-8 px-2 text-muted hover:bg-sunken hover:text-ink"
      }`}
      trigger={
        <>
          <span className="truncate">{text}</span>
          <ChevronDown size={13} className="ml-auto shrink-0 text-faint" />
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
    <div className="flex flex-col gap-3 p-3">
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
      {loading && !providers && <Empty>Asking the installed CLIs…</Empty>}
      {problem && (
        <p role="status" className="selectable px-1 text-[12px] leading-relaxed text-running">
          <Inline text={problem} />
        </p>
      )}
      {value.provider === "offline" && (
        <p className="px-1 text-[12px] leading-relaxed text-faint">
          The plan is built on this Mac from your request and the repository. No tokens are used.
        </p>
      )}
      {provider?.installed && (
        <>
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
          <form
            className="flex items-center gap-1.5 border-t border-line pt-3"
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
              className="h-7 min-w-0 flex-1 rounded-[6px] border border-line bg-surface px-2 font-mono text-[11.5px]"
            />
            <button
              type="submit"
              aria-label="Use this model"
              disabled={!validModel(other) || other === value.model}
              className="flex size-7 items-center justify-center rounded-[6px] text-muted hover:bg-sunken disabled:opacity-40"
            >
              {!listed && other === value.model ? <Check size={14} /> : <CornerDownLeft size={14} />}
            </button>
          </form>
          {efforts.length > 0 && (
            <div className="flex flex-col gap-1.5 border-t border-line pt-3">
              <span className="eyebrow px-1">Reasoning effort</span>
              <div role="radiogroup" aria-label="Reasoning effort" className="flex flex-wrap gap-1">
                {[{ id: null, description: "The CLI chooses" }, ...efforts].map((e) => (
                  <button
                    key={e.id ?? "default"}
                    type="button"
                    role="radio"
                    aria-checked={value.effort === e.id}
                    title={e.description ?? undefined}
                    onClick={() => onChange({ ...value, effort: e.id })}
                    className="h-7 rounded-[6px] px-2.5 text-[12px] text-muted hover:bg-sunken aria-checked:bg-accent-soft aria-checked:font-medium aria-checked:text-ink"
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
      className="flex items-start gap-2 rounded-[7px] px-2 py-1.5 text-left hover:bg-sunken aria-checked:bg-accent-soft"
    >
      <span className="min-w-0 flex-1">
        <span className="block text-[12.5px] font-medium">{name}</span>
        {note && <span className="block text-[11.5px] leading-snug text-faint">{note}</span>}
      </span>
      {checked && <Check size={14} className="mt-0.5 shrink-0" />}
    </button>
  );
}
