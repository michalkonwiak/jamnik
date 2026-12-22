import { useMotionPreference } from "../app/preferences";
import { motion } from "motion/react";
// Design-system primitives. Every screen builds on these and the tokens in styles.css.
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Tone } from "../core/runs";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary: "primary shadow-[0_1px_0_rgb(255_255_255/0.12)_inset,0_1px_2px_rgb(0_0_0/0.2)]",
  secondary:
    "bg-raised text-ink border border-line-strong hover:border-faint/60 active:bg-sunken shadow-[0_1px_1px_rgb(0_0_0/0.04)]",
  ghost: "text-muted hover:text-ink hover:bg-sunken",
  danger: "text-refuted border border-refuted/35 hover:bg-refuted-soft",
};

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  children,
  shortcut,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: "md" | "lg";
  shortcut?: string;
}) {
  const height = size === "lg" ? "h-10 px-4 text-[13px]" : "h-8 px-3 text-[12.5px]";
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-[7px] font-medium whitespace-nowrap transition-[background,border,color,opacity] duration-100 select-none disabled:pointer-events-none disabled:opacity-40 ${height} ${VARIANTS[variant]} ${className}`}
      {...props}
    >
      {children}
      {shortcut && <Kbd onDark={variant === "primary"}>{shortcut}</Kbd>}
    </button>
  );
}

export function Kbd({ children, onDark = false }: { children: ReactNode; onDark?: boolean }) {
  const look = onDark ? "text-current/80" : "text-faint border border-line bg-surface";
  return (
    <kbd
      className={`inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[4px] px-1 font-mono text-[10.5px] leading-none ${look}`}
    >
      {children}
    </kbd>
  );
}

const DOT: Record<Tone, string> = {
  confirmed: "bg-confirmed",
  refuted: "bg-refuted",
  inconclusive: "bg-inconclusive",
  running: "bg-running pulse",
  neutral: "bg-faint/60",
};

export function Dot({ tone, className = "" }: { tone: Tone; className?: string }) {
  return (
    <span aria-hidden className={`inline-block size-[7px] shrink-0 rounded-full ${DOT[tone]} ${className}`} />
  );
}

const STAMP: Record<Tone, string> = {
  confirmed: "text-confirmed border-confirmed/40 bg-confirmed-soft",
  refuted: "text-refuted border-refuted/40 bg-refuted-soft",
  inconclusive: "text-inconclusive border-inconclusive/40 bg-inconclusive-soft",
  running: "text-running border-running/40 bg-running-soft",
  neutral: "text-muted border-line-strong bg-sunken",
};

/** A verdict or state, set like an inspection stamp: the word always carries the meaning. */
export function Stamp({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex h-[20px] shrink-0 items-center gap-1.5 rounded-[4px] border px-1.5 font-mono text-[10.5px] font-medium tracking-[0.06em] uppercase ${STAMP[tone]}`}
    >
      {children}
    </span>
  );
}

export function Eyebrow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`eyebrow ${className}`}>{children}</div>;
}

/** A titled part of a sheet, separated by a hairline rule. */
export function Clause({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-3 border-t border-line pt-4">
      <header className="flex items-baseline justify-between gap-3">
        <h3 className="eyebrow">{title}</h3>
        {aside != null && <div className="font-mono text-[10.5px] text-faint">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-[12.5px] text-faint">{children}</p>;
}

const CALLOUT: Record<"refuted" | "confirmed" | "running" | "neutral", string> = {
  refuted: "border-refuted/30 bg-refuted-soft text-refuted",
  confirmed: "border-confirmed/30 bg-confirmed-soft text-confirmed",
  running: "border-running/30 bg-running-soft text-running",
  neutral: "border-line bg-sunken/70 text-muted",
};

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
    <div
      role={tone === "refuted" ? "alert" : "status"}
      className={`rise flex flex-col gap-1.5 rounded-[9px] border px-3.5 py-3 text-[12.5px] ${CALLOUT[tone]}`}
    >
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className="selectable leading-relaxed text-ink/80">{children}</div>}
      {actions && <div className="mt-1.5 flex flex-wrap gap-2">{actions}</div>}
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

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T | null;
  options: { value: T; label: string; disabled?: boolean; title?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  const index = options.findIndex((o) => o.value === value);
  const reduced = useMotionPreference();
  const available = options.filter((o) => !o.disabled);
  const selected = available.find((o) => o.value === value) ?? available[0];
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="relative isolate grid auto-cols-fr grid-flow-col rounded-[8px] bg-sunken p-[3px] font-sans"
      onKeyDown={(e) => {
        if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key) || !selected) return;
        e.preventDefault();
        const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
        const index = (available.indexOf(selected) + step + available.length) % available.length;
        const next = available[index]!;
        e.currentTarget.querySelectorAll("button")[options.indexOf(next)]?.focus();
        onChange(next.value);
      }}
    >
      {index >= 0 && (
        <span aria-hidden className="pointer-events-none absolute inset-[3px] -z-10">
          <motion.span
            initial={false}
            style={{ width: `${100 / options.length}%` }}
            animate={{ x: `${index * 100}%` }}
            transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 560, damping: 39 }}
            className="block h-full rounded-[6px] bg-raised shadow-sm"
          />
        </span>
      )}
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          disabled={o.disabled}
          title={o.title}
          tabIndex={o === selected ? 0 : -1}
          onClick={() => onChange(o.value)}
          className="relative min-h-7 min-w-0 rounded-[6px] px-2 text-[12px] font-medium text-muted hover:text-ink disabled:opacity-45 aria-checked:text-ink"
        >
          {o.label}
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
  return (
    <label className="flex cursor-default items-center justify-between gap-3 text-[12.5px] text-muted">
      <span>{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative h-[18px] w-[30px] shrink-0 rounded-full transition-colors ${
          checked ? "bg-accent" : "bg-line-strong"
        }`}
      >
        <span
          className={`absolute top-[2px] left-[2px] size-[14px] rounded-full bg-accent-ink shadow transition-transform ${
            checked ? "translate-x-[12px]" : ""
          }`}
        />
      </button>
    </label>
  );
}

export function Sygnet({ className = "" }: { className?: string }) {
  return <span aria-hidden className={`sygnet ${className}`} />;
}

/** Core's messages mark commands and paths with backticks; show those parts as code. */
export function Inline({ text }: { text: string }) {
  const parts = text.split(/`([^`]+)`/g);
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <code key={i} className="rounded-[4px] bg-sunken px-1 font-mono text-[0.92em]">
            {part}
          </code>
        ) : (
          part
        ),
      )}
    </>
  );
}
