import { motion } from "motion/react";
import { type ReactNode, useLayoutEffect, useRef } from "react";
import { useMotionPreference } from "../app/preferences";
import { Glyph } from "./Glyph";

export function Modal({
  title,
  children,
  onClose,
  className = "",
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  className?: string;
}) {
  const still = useMotionPreference();
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <motion.dialog
      initial={still ? false : { opacity: 0, y: 14, scaleX: 0.94, scaleY: 0.98 }}
      animate={{ opacity: 1, y: 0, scaleX: 1, scaleY: 1 }}
      transition={{ type: "spring", stiffness: 520, damping: 36, opacity: { duration: 0.12 } }}
      ref={ref}
      aria-label={title}
      className={`modal ${className}`}
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[inherit] flex-col">
        <header className="flex shrink-0 items-center justify-between py-3 pr-3 pl-6">
          <h2 className="display text-[17px]">{title}</h2>
          <button type="button" className="icon-btn" aria-label={`Close ${title}`} onClick={onClose}>
            <Glyph name="cross" />
          </button>
        </header>
        {children}
      </div>
    </motion.dialog>
  );
}
