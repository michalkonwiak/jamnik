// Design-system primitives. Every screen builds on these and the tokens in styles.css.
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Tone } from "../core/runs";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary:
    "bg-accent text-accent-ink hover:brightness-105 active:brightness-95 shadow-[0_1px_0_rgba(0,0,0,0.12)]",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-raised active:bg-sunken",
  ghost: "text-muted hover:text-ink hover:bg-sunken",
  danger: "bg-surface text-refuted border border-line-strong hover:bg-refuted-soft",
};

export function Button({
  variant = "secondary",
  className = "",
  children,
  shortcut,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  shortcut?: string;
}) {
  return (
    <button
      type="button"
      className={`inline-flex h-7 items-center gap-2 rounded-md px-2.5 text-[12.5px] font-medium transition-[background,filter,color] duration-100 disabled:pointer-events-none disabled:opacity-45 ${VARIANTS[variant]} ${className}`}
      {...props}
    >
      {children}
      {shortcut && <Kbd tone={variant === "primary" ? "onAccent" : "default"}>{shortcut}</Kbd>}
    </button>
  );
}

export function Kbd({
  children,
  tone = "default",
}: {
  children: ReactNode;
  tone?: "default" | "onAccent";
}) {
  const look = tone === "onAccent" ? "bg-black/12 text-accent-ink/80" : "bg-sunken text-faint";
  return (
    <kbd className={`rounded px-1 font-sans text-2xs leading-4 font-medium ${look}`}>{children}</kbd>
  );
}

const DOT: Record<Tone, string> = {
  confirmed: "bg-confirmed",
  refuted: "bg-refuted",
  inconclusive: "bg-inconclusive",
  running: "bg-running pulse",
  neutral: "bg-faint",
};

export function Dot({ tone }: { tone: Tone }) {
  return <span aria-hidden className={`inline-block size-2 shrink-0 rounded-full ${DOT[tone]}`} />;
}

const BADGE: Record<Tone, string> = {
  confirmed: "bg-confirmed-soft text-confirmed",
  refuted: "bg-refuted-soft text-refuted",
  inconclusive: "bg-inconclusive-soft text-inconclusive",
  running: "bg-running-soft text-running",
  neutral: "bg-sunken text-muted",
};

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex h-5 items-center gap-1.5 rounded px-1.5 text-2xs font-semibold tracking-wide uppercase ${BADGE[tone]}`}
    >
      {children}
    </span>
  );
}

export function Section({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2">
      <header className="flex items-baseline justify-between gap-3">
        <h3 className="text-2xs font-semibold tracking-wider text-faint uppercase">{title}</h3>
        {aside && <div className="text-2xs text-faint">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-[12.5px] text-faint">{children}</p>;
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <p
      role="alert"
      className="selectable rounded-md border border-refuted/30 bg-refuted-soft px-3 py-2 text-[12.5px] text-refuted"
    >
      {message}
    </p>
  );
}

export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <code className={`font-mono text-[11.5px] ${className}`}>{children}</code>;
}

export function Sygnet({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" fill="none" aria-hidden className={className}>
      <circle cx="38" cy="13" r="5.5" fill="currentColor" />
      <path
        d="M38 26 V41 C38 50.5 31.5 55 25 55 C20 55 16.5 52 15 47.5"
        stroke="currentColor"
        strokeWidth="9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
