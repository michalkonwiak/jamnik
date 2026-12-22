import { readLocal, saveLocal } from "./storage";
import { useMotionPreference } from "../app/preferences";
import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useEffect, useRef, useState } from "react";

export function useWide(min = 1120) {
  const query = `(min-width: ${min}px)`;
  const [wide, setWide] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const update = () => setWide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return wide;
}

const panels = {
  navigation: { min: 212, initial: 246, max: 360, fraction: 0.25, direction: 1 },
  inspector: { min: 284, initial: 312, max: 460, fraction: 0.31, direction: -1 },
};

export function Panel({
  side,
  open,
  docked,
  onClose,
  children,
}: {
  side: keyof typeof panels;
  open: boolean;
  docked: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const { min, initial, max, fraction, direction } = panels[side];
  const key = "jamnik.width." + side;
  const [preferred, setPreferred] = useState(() => Number(readLocal(key)) || initial);
  const [viewport, setViewport] = useState(innerWidth);
  const dialog = useRef<HTMLDialogElement>(null);
  const [dragging, setDragging] = useState(false);
  const reduce = useMotionPreference();
  const limit = Math.max(min, Math.min(max, Math.floor(viewport * fraction)));
  const width = Math.min(limit, Math.max(min, preferred));
  useEffect(() => {
    const resize = () => setViewport(innerWidth);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    const drawer = dialog.current;
    if (!docked && open) drawer?.showModal();
    return () => drawer?.close();
  }, [open, docked]);
  const resize = (value: number) => {
    const size = Math.min(limit, Math.max(min, value));
    setPreferred(size);
    saveLocal(key, String(size));
  };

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
            aria-label={`Close ${side}`}
            className="absolute top-2 right-3 z-10 rounded-md p-2 hover:bg-sunken"
            onClick={onClose}
          >
            <X size={16} />
          </button>
          {children}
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
          transition={{ duration: reduce || dragging ? 0 : 0.18, ease: [0.2, 0.78, 0.2, 1] }}
          style={{ width }}
        >
          <div className="panel-body" style={{ width }}>
            {children}
          </div>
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
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Workspace({
  main,
  inspector,
  wide,
  open,
  onClose,
}: {
  main: ReactNode;
  inspector: ReactNode;
  wide: boolean;
  open: boolean;
  onClose: () => void;
}) {
  return (
    <div className="relative flex min-h-0 flex-1">
      <div className="document rise min-w-0 flex-1 overflow-y-auto">{main}</div>
      <Panel side="inspector" docked={wide} open={open} onClose={onClose}>
        <aside aria-label="Inspector" className="h-full overflow-y-auto border-l border-line bg-canvas">
          {inspector}
        </aside>
      </Panel>
    </div>
  );
}
