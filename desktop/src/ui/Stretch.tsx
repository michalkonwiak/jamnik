import { animate, motion, useMotionValue, useTransform } from "motion/react";
import { type KeyboardEvent, type ReactNode, type RefObject, useLayoutEffect, useRef } from "react";
import { useMotionPreference } from "../app/preferences";
import { DogBody, type Mood, NATURAL } from "./Dog";
import { HEAD, STILL, TAIL } from "./motion";

type Axis = "x" | "y";

/** Both ends of a body that reaches for the item marked `data-stretch={at}` in the parent of
 * `ref`: the leading end sets off first and the other end follows. */
function useBody(ref: RefObject<Element | null>, at: string | null, axis: Axis) {
  const start = useMotionValue(0);
  const end = useMotionValue(0);
  const placed = useRef(false);
  const still = useMotionPreference();
  useLayoutEffect(() => {
    const parent = ref.current!.parentElement!;
    const item = at === null ? null : parent.querySelector<HTMLElement>(`[data-stretch="${CSS.escape(at)}"]`);
    if (!item) {
      placed.current = false;
      start.jump(0);
      end.jump(0);
      return;
    }
    const place = (jump: boolean) => {
      const from = axis === "x" ? item.offsetLeft : item.offsetTop;
      const to = from + (axis === "x" ? item.offsetWidth : item.offsetHeight);
      if (jump || still || !placed.current) {
        start.jump(from);
        end.jump(to);
      } else {
        const ahead = from + to > start.get() + end.get();
        animate(start, from, ahead ? TAIL : HEAD);
        animate(end, to, ahead ? HEAD : TAIL);
      }
      placed.current ||= to > from;
    };
    place(false);
    // Later size changes are layout, not travel: the mark keeps up without a spring.
    let first = true;
    const watch = new ResizeObserver(() => {
      // A dialog is laid out only after its contents have mounted.
      if (first && placed.current) first = false;
      else place(true);
    });
    watch.observe(parent);
    watch.observe(item);
    return () => watch.disconnect();
  }, [ref, at, axis, start, end, still]);
  return [start, end] as const;
}

/** The mark that says where you are. Put it inside a positioned parent whose items carry
 * `data-stretch`. */
export function Stretch({ at, axis = "x", className }: { at: string | null; axis?: Axis; className: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [start, end] = useBody(ref, at, axis);
  const size = useTransform(() => Math.max(0, end.get() - start.get()));
  return (
    <motion.span
      ref={ref}
      aria-hidden
      className={`pointer-events-none absolute ${className}`}
      style={axis === "x" ? { left: start, width: size } : { top: start, height: size }}
    />
  );
}

/** The same mark as a dachshund that stands under the chosen item, as long as the item is wide. */
export function Runner({
  at,
  inset,
  height,
  mood,
  className = "",
}: {
  at: string | null;
  /** The items' own padding, which the dog leaves free. */
  inset: number;
  height: number;
  mood: Mood;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const [start, end] = useBody(ref, at, "x");
  const scale = height / 64;
  const x = useTransform(() => start.get() + inset);
  const extra = useTransform(() => Math.max(0, (end.get() - start.get() - 2 * inset) / scale - NATURAL));
  const opacity = useTransform(() => (end.get() > start.get() ? 1 : 0));
  return (
    <motion.span
      ref={ref}
      aria-hidden
      className={`pointer-events-none absolute left-0 ${className}`}
      style={{ x, opacity }}
    >
      <DogBody extra={extra} height={height} mood={mood} />
    </motion.span>
  );
}

/** A list whose hover highlight is one body that runs after the pointer. Rows carry `data-row`.
 * The up and down arrows move between rows; with `follow` they also open the row. */
export function Trail({
  children,
  follow = false,
  className = "",
}: {
  children: ReactNode;
  follow?: boolean;
  className?: string;
}) {
  const start = useMotionValue(0);
  const end = useMotionValue(0);
  const height = useTransform(() => Math.max(0, end.get() - start.get()));
  const opacity = useMotionValue(0);
  const row = useRef<Element | null>(null);
  const still = useMotionPreference();

  const leave = () => {
    row.current = null;
    animate(opacity, 0, { duration: still ? 0 : 0.12 });
  };
  const step = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.key !== "ArrowDown" && e.key !== "ArrowUp") || e.metaKey || !(e.target instanceof HTMLButtonElement)) return;
    const rows = [...e.currentTarget.querySelectorAll<HTMLElement>("[data-row]")].map((r) =>
      r instanceof HTMLButtonElement ? r : r.querySelector("button")!,
    );
    const now = rows.findIndex((r) => r === e.target || r.closest("[data-row]")!.contains(e.target as Node));
    const next = rows[now + (e.key === "ArrowDown" ? 1 : -1)];
    if (now === -1 || !next) return;
    e.preventDefault();
    next.focus();
    if (follow) next.click();
  };
  return (
    <div
      className={`relative isolate ${className}`}
      onKeyDown={step}
      onPointerOver={(e) => {
        const next = (e.target as Element).closest<HTMLElement>("[data-row]");
        if (!next || next === row.current) return;
        const box = e.currentTarget.getBoundingClientRect();
        const at = next.getBoundingClientRect();
        const from = at.top - box.top;
        const to = at.bottom - box.top;
        if (still || opacity.get() < 0.05) {
          start.jump(from);
          end.jump(to);
        } else {
          const ahead = from > start.get();
          animate(start, from, ahead ? TAIL : HEAD);
          animate(end, to, ahead ? HEAD : TAIL);
        }
        animate(opacity, 1, still ? STILL : { duration: 0.08 });
        row.current = next;
      }}
      onPointerLeave={leave}
    >
      <motion.span
        aria-hidden
        className="trail pointer-events-none absolute inset-x-0 -z-10"
        style={{ top: start, height, opacity }}
      />
      {children}
    </div>
  );
}

/** Work in progress of unknown length: a body that inches forward. */
export function Inching({ label, className = "" }: { label: string; className?: string }) {
  return (
    <p role="status" className={`flex items-center gap-3 text-[13px] text-muted ${className}`}>
      <span aria-hidden className="inching" />
      {label}
    </p>
  );
}
