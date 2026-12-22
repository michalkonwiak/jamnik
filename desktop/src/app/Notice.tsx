import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import type { RunView } from "../core/protocol";
import { statusLabel, statusTone } from "../core/runs";
import { Button, Glyph, Mark } from "../ui/kit";
import { useMotionPreference } from "./preferences";

const STAYS = 9000;

/** A run that ended while the user was looking at something else. */
export function Notice({ run, onOpen, onClose }: { run: RunView | null; onOpen: (r: RunView) => void; onClose: () => void }) {
  const still = useMotionPreference();
  const [held, setHeld] = useState(false);
  useEffect(() => {
    if (!run || held) return;
    const timer = setTimeout(onClose, STAYS);
    return () => clearTimeout(timer);
  }, [run, held, onClose]);
  return (
    <div role="status" className="pointer-events-none fixed inset-x-0 bottom-6 z-30 flex justify-center px-4">
      <AnimatePresence>
        {run && (
          <motion.div
            key={run.id}
            // It comes in short and stretches to its length, as everything here does.
            initial={still ? false : { opacity: 0, y: 24, scaleX: 0.7 }}
            animate={{ opacity: 1, y: 0, scaleX: 1 }}
            exit={{ opacity: 0, y: 12, transition: { duration: still ? 0 : 0.14 } }}
            transition={{ type: "spring", stiffness: 420, damping: 30 }}
            onPointerEnter={() => setHeld(true)}
            onPointerLeave={() => setHeld(false)}
            onFocus={() => setHeld(true)}
            onBlur={() => setHeld(false)}
            className="glass pointer-events-auto flex max-w-xl items-center gap-3 rounded-[4px] py-2 pr-2 pl-4 shadow-pop"
          >
            <Mark tone={statusTone(run)} />
            <span className="min-w-0 truncate text-[13px]">
              <span className="font-semibold">{statusLabel(run)}</span> {run.intent ?? `Run ${run.id}`}
            </span>
            <Button className="ml-2 shrink-0" onClick={() => onOpen(run)}>
              Open run
            </Button>
            <button type="button" className="icon-btn shrink-0" aria-label="Dismiss" onClick={onClose}>
              <Glyph name="cross" size={8} />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
