import { AnimatePresence, motion } from "motion/react";
import { type CSSProperties, type ReactNode, useEffect, useRef, useState } from "react";
import { Glyph } from "../ui/Glyph";
import { useMotionPreference } from "./preferences";
import { readLocal, saveLocal } from "./storage";

/** Below this the side panes become drawers, and lists and their details take turns. */
export const DOCKED = 850;

export function useWide(min = 1120) {
  const query = `(min-width: ${min}px)`;
  const [wide, setWide] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const update = () => setWide(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return wide;
}

const panes = {
  navigation: { min: 220, initial: 268, max: 380, fraction: 0.28, direction: 1 },
  list: { min: 280, initial: 348, max: 520, fraction: 0.42, direction: 1 },
  inspector: { min: 284, initial: 312, max: 460, fraction: 0.31, direction: -1 },
};
type Side = keyof typeof panes;

/** A pane's width: what the user chose, within what the window allows, and the handle to choose. */
function usePane(side: Side) {
  const { min, initial, max, fraction, direction } = panes[side];
  const key = `jamnik.width.${side}`;
  const [preferred, setPreferred] = useState(() => Number(readLocal(key)) || initial);
  const [viewport, setViewport] = useState(innerWidth);
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    const resize = () => setViewport(innerWidth);
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  const limit = Math.max(min, Math.min(max, Math.floor(viewport * fraction)));
  const width = Math.min(limit, Math.max(min, preferred));
  const resize = (value: number) => {
    const size = Math.min(limit, Math.max(min, value));
    setPreferred(size);
    saveLocal(key, String(size));
  };
  const grip = (
    <div
      role="separator"
      aria-label={`Resize ${side}`}
      tabIndex={0}
      aria-orientation="vertical"
      aria-valuemin={min}
      aria-valuemax={limit}
      aria-valuenow={width}
      className="grip"
      onDoubleClick={() => resize(initial)}
      onPointerDown={(e) => {
        setDragging(true);
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onLostPointerCapture={() => setDragging(false)}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          resize(direction === 1 ? e.clientX : viewport - e.clientX);
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault();
          resize(width + direction * (e.key === "ArrowRight" ? 12 : -12));
        }
      }}
    />
  );
  return { width, dragging, grip };
}

/** A pane at the window's edge that opens and closes; a drawer when there is no room to dock it. */
export function Panel({
  side,
  open,
  docked,
  onClose,
  children,
}: {
  side: "navigation" | "inspector";
  open: boolean;
  docked: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const { width, dragging, grip } = usePane(side);
  const dialog = useRef<HTMLDialogElement>(null);
  const still = useMotionPreference();
  useEffect(() => {
    const drawer = dialog.current;
    if (!docked && open) drawer?.showModal();
    return () => drawer?.close();
  }, [open, docked]);

  if (!docked)
    return open ? (
      <dialog
        ref={dialog}
        className={`drawer ${side}`}
        aria-label={side}
        onCancel={onClose}
        onClick={(e) => {
          if (e.target === e.currentTarget) onClose();
        }}
      >
        <div className="flex h-full flex-col">
          <button
            type="button"
            aria-label={`Close ${side}`}
            className="icon-btn !absolute top-3 right-3 z-10"
            onClick={onClose}
          >
            <Glyph name="cross" />
          </button>
          <div className={`min-h-0 flex-1 ${side === "navigation" ? "pt-9" : ""}`}>{children}</div>
        </div>
      </dialog>
    ) : null;

  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.div
          className={`dock ${side}`}
          initial={{ width: 0 }}
          animate={{ width }}
          exit={{ width: 0 }}
          transition={still || dragging ? { duration: 0 } : { type: "spring", stiffness: 520, damping: 44 }}
        >
          <div className="panel-body" style={{ width }}>
            {children}
          </div>
          {grip}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** What is being worked on, with its settings beside it and its decision below. */
export function Workspace({
  main,
  footer,
  inspector,
  wide,
  open,
  onClose,
}: {
  main: ReactNode;
  footer?: ReactNode;
  inspector: ReactNode;
  wide: boolean;
  open: boolean;
  onClose: () => void;
}) {
  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="document min-h-0 flex-1 overflow-y-auto">{main}</div>
        {footer}
      </div>
      <Panel side="inspector" docked={wide} open={open} onClose={onClose}>
        <aside aria-label="Inspector" className="pane flex h-full flex-col">
          {inspector}
        </aside>
      </Panel>
    </div>
  );
}

/** A list and the detail of what is chosen in it. In a narrow window they take turns. */
export function Split({ list, detail, chosen }: { list: ReactNode; detail: ReactNode; chosen: boolean }) {
  const docked = useWide(DOCKED);
  const { width, grip } = usePane("list");
  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      <div
        hidden={!docked && chosen}
        className="navigation pane relative shrink-0"
        style={{ width: docked ? width : "100%" }}
      >
        <div className="flex h-full min-h-0 flex-col">{list}</div>
        {docked && grip}
      </div>
      <div hidden={!docked && !chosen} className="document min-w-0 flex-1 overflow-y-auto">
        {detail}
      </div>
    </div>
  );
}

/** The way back from a detail to its list, where only one of them fits. */
export function BackTo({ label, onClick }: { label: string; onClick: () => void }) {
  if (useWide(DOCKED)) return null;
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex items-center gap-2 self-start text-[13px] font-medium text-muted hover:text-ink"
    >
      <Glyph name="back" /> {label}
    </button>
  );
}

/** One place in the window. It stays as it was left while the user is somewhere else. */
export function arriving(side: number): CSSProperties {
  return { "--arrive": `${side * 18}px` } as CSSProperties;
}
