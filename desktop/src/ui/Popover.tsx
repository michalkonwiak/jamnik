import { type ReactNode, useId, useLayoutEffect, useRef, useState } from "react";

const GAP = 4;
const EDGE = 8;

/** A panel anchored to its trigger, in the browser's top layer: Escape and an outside click close
 * it and focus returns to the trigger. */
export function Popover({
  label,
  trigger,
  triggerClass = "",
  disabled,
  width = 340,
  children,
}: {
  label: string;
  trigger: ReactNode;
  triggerClass?: string;
  disabled?: boolean;
  width?: number;
  children: (close: () => void) => ReactNode;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const at = button.current!.getBoundingClientRect();
      const box = panel.current!;
      const below = innerHeight - at.bottom - GAP - EDGE;
      const above = at.top - GAP - EDGE;
      const up = below < Math.min(box.scrollHeight, 380) && above > below;
      box.style.left = `${Math.max(EDGE, Math.min(at.left, innerWidth - box.offsetWidth - EDGE))}px`;
      box.style.maxHeight = `${Math.max(up ? above : below, 160)}px`;
      box.style.top = up ? "auto" : `${at.bottom + GAP}px`;
      box.style.bottom = up ? `${innerHeight - at.top + GAP}px` : "auto";
    };
    place();
    const watch = new ResizeObserver(place);
    watch.observe(panel.current!);
    addEventListener("resize", place);
    return () => {
      watch.disconnect();
      removeEventListener("resize", place);
    };
  }, [open]);

  return (
    <>
      <button
        ref={button}
        type="button"
        disabled={disabled}
        popoverTarget={id}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label}
        className={triggerClass}
      >
        {trigger}
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        role="dialog"
        aria-label={label}
        className="popover"
        style={{ width: `min(${width}px, calc(100vw - ${EDGE * 2}px))` }}
        onToggle={(e) => {
          if (e.target === e.currentTarget) setOpen(e.newState === "open");
        }}
      >
        {open && children(() => panel.current?.hidePopover())}
      </div>
    </>
  );
}
