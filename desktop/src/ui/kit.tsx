// JAMNIK's components. Every screen is built from these and the tokens in styles.css.
import { type ButtonHTMLAttributes, type ReactNode, useId } from "react";
import type { Tone } from "../core/runs";
import { Dog } from "./Dog";
import { Glyph, type GlyphName } from "./Glyph";
import { fillFrom } from "./motion";
import { Inching, Stretch } from "./Stretch";

export { Dog, Glyph, Inching };

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  children,
  shortcut,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "md" | "lg"; shortcut?: string }) {
  return (
    <button
      type="button"
      onPointerEnter={fillFrom}
      className={`btn ${variant} ${size === "lg" ? "large" : ""} ${className}`}
      {...props}
    >
      {children}
      {shortcut && <kbd className="font-sans text-[11.5px] opacity-65">{shortcut}</kbd>}
    </button>
  );
}

/** A small action inside a line of text or at the end of a row. */
export function Quiet({
  children,
  label,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      className={`link shrink-0 text-[12px] text-muted hover:text-ink disabled:opacity-40 ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="font-sans text-[11.5px] whitespace-nowrap text-faint">{children}</kbd>;
}

const MARK: Record<Tone, { glyph: GlyphName; color: string }> = {
  confirmed: { glyph: "check", color: "text-confirmed" },
  refuted: { glyph: "cross", color: "text-refuted" },
  inconclusive: { glyph: "ring", color: "text-inconclusive" },
  running: { glyph: "block", color: "text-running alive" },
  neutral: { glyph: "dot", color: "text-faint" },
};

/** The shape of an outcome. Shape and color say the same thing, so neither is needed alone. */
export function Mark({ tone, size = 12, className = "" }: { tone: Tone; size?: number; className?: string }) {
  const m = MARK[tone];
  return <Glyph name={m.glyph} size={size} className={`${m.color} ${className}`} />;
}

/** An outcome in words, with its mark. */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 text-[13px] font-semibold whitespace-nowrap">
      <Mark tone={tone} />
      {children}
    </span>
  );
}

/** A titled part of a page. The title and the space above it do the separating. */
export function Clause({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <header className="flex min-h-7 items-center justify-between gap-3">
        <h3 className="text-[14px] font-semibold tracking-[-0.01em]">{title}</h3>
        {aside != null && <div className="text-[12px] text-faint">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

/** Reference material: there when wanted, one line when not. */
export function Fold({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <details className="fold group">
      <summary className="flex w-fit list-none items-center gap-2.5 text-[13.5px] font-medium text-muted hover:text-ink">
        <Glyph name="right" size={8} className="transition-transform duration-150 group-open:rotate-90" />
        {title}
        {count !== undefined && <span className="font-mono text-[10.5px] text-faint">{count}</span>}
      </summary>
      <div className="mt-3 flex flex-col gap-3">{children}</div>
    </details>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="max-w-[62ch] text-[12.5px] leading-relaxed text-faint">{children}</p>;
}

const CALLOUT = {
  refuted: "bg-refuted-soft",
  confirmed: "bg-confirmed-soft",
  running: "bg-running-soft",
  neutral: "bg-inconclusive-soft",
} as const;

/** Something the user has to know before going on. */
export function Callout({
  tone = "neutral",
  title,
  children,
  actions,
}: {
  tone?: keyof typeof CALLOUT;
  title?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div role={tone === "refuted" ? "alert" : "status"} className={`rise flex gap-3 px-4 py-3.5 ${CALLOUT[tone]}`}>
      <Mark tone={tone === "neutral" ? "inconclusive" : tone} className="mt-[4px]" />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 text-[13px]">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="selectable leading-relaxed text-ink/85">{children}</div>}
        {actions && <div className="mt-1.5 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return <Callout tone="refuted">{error instanceof Error ? error.message : String(error)}</Callout>;
}

export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <code className={`font-mono text-[11.5px] ${className}`}>{children}</code>;
}

const SEGMENTS = {
  choice: {
    list: "w-fit max-w-full bg-ink/9 p-[3px] [clip-path:var(--stepped)]",
    mark: "inset-y-[3px] -z-10 bg-pick",
    item: "h-[26px] px-3 text-[12.5px] focus-visible:-outline-offset-2 aria-checked:text-ink",
  },
  tabs: {
    list: "max-w-full gap-5",
    mark: "bottom-0 h-[3px] bg-signal",
    item: "h-9 text-[13.5px] aria-checked:text-ink",
  },
  rail: {
    list: "flex-col",
    mark: "left-0 w-[3px] bg-signal",
    item: "h-9 px-4 text-left text-[13.5px] focus-visible:-outline-offset-3 aria-checked:text-ink",
  },
} as const;

/** One of a few. As `tabs` or a `rail` it names parts of a page; as `choice` it sets a value. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  look = "choice",
}: {
  value: T | null;
  options: { value: T; label: ReactNode; count?: number; disabled?: boolean; title?: string }[];
  onChange: (v: T) => void;
  label: string;
  look?: "tabs" | "choice" | "rail";
}) {
  const available = options.filter((o) => !o.disabled);
  const selected = available.find((o) => o.value === value) ?? available[0];
  const style = SEGMENTS[look];
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={`relative isolate flex ${style.list}`}
      onKeyDown={(e) => {
        if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key) || !selected) return;
        e.preventDefault();
        const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
        const next = available[(available.indexOf(selected) + step + available.length) % available.length]!;
        e.currentTarget.querySelectorAll("button")[options.indexOf(next)]?.focus();
        onChange(next.value);
      }}
    >
      <Stretch key={look} at={value} axis={look === "rail" ? "y" : "x"} className={style.mark} />
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          data-stretch={o.value}
          aria-checked={value === o.value}
          disabled={o.disabled}
          title={o.title}
          tabIndex={o === selected ? 0 : -1}
          onClick={() => onChange(o.value)}
          className={`relative min-w-0 truncate font-medium text-muted transition-colors duration-100 enabled:hover:text-ink disabled:opacity-40 ${style.item}`}
        >
          {o.label}
          {o.count !== undefined && (
            <span className="ml-1.5 font-mono text-[10.5px] text-faint">{o.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
}) {
  const id = useId();
  return (
    <label htmlFor={id} className="group flex cursor-pointer items-center justify-between gap-4 text-[12.5px] text-muted">
      <span>{label}</span>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative h-[18px] w-[34px] shrink-0 transition-colors duration-150 [clip-path:var(--stepped)] [--step:2px] focus-visible:-outline-offset-2 ${
          checked ? "bg-signal" : "bg-line-strong"
        }`}
      >
        {/* The knob stretches across and pulls itself together on the other side. */}
        <span
          className={`absolute inset-y-[4px] bg-raised transition-[left,right] ${
            checked
              ? "right-[5px] left-[19px] !bg-signal-ink [transition-duration:220ms,90ms]"
              : "right-[19px] left-[5px] [transition-duration:90ms,220ms]"
          }`}
        />
      </button>
    </label>
  );
}

/** Command names in backticks, set in mono. */
export function Inline({ text }: { text: string }) {
  return (
    <>
      {text.split(/`([^`]+)`/).map((part, i) =>
        i % 2 ? (
          <code key={i} className="font-mono text-[0.92em] text-ink">
            {part}
          </code>
        ) : (
          part
        ),
      )}
    </>
  );
}
