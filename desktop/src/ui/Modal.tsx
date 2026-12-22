import { useLayoutEffect, useRef, type ReactNode } from "react";
import { motion } from "motion/react";
import { useMotionPreference } from "../app/preferences";
import { X } from "lucide-react";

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
  const reduced = useMotionPreference();
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <motion.dialog
      initial={reduced ? false : { opacity: 0, y: 7, scale: 0.985 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 540, damping: 40 }}
      ref={ref}
      aria-label={title}
      className={`modal ${className}`}
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[inherit] flex-col">
        <header className="flex shrink-0 items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <button
            type="button"
            className="rounded-md p-1.5 text-muted hover:bg-sunken"
            aria-label={`Close ${title}`}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </header>
        {children}
      </div>
    </motion.dialog>
  );
}
