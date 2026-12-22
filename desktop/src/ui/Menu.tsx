import { type MouseEvent, type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

export interface MenuItem {
  label: string;
  onSelect: () => void;
  disabled?: boolean;
}

interface Open {
  x: number;
  y: number;
  items: MenuItem[];
  from: HTMLElement;
}

/** A context menu at the pointer. Everything in it can also be done without it. */
export function useMenu(): [menu: ReactNode, open: (e: MouseEvent<HTMLElement>, items: MenuItem[]) => void] {
  const [at, setAt] = useState<Open | null>(null);
  const open = useCallback((e: MouseEvent<HTMLElement>, items: MenuItem[]) => {
    e.preventDefault();
    setAt({ x: e.clientX, y: e.clientY, items, from: e.currentTarget });
  }, []);
  return [at && <Menu key={`${at.x} ${at.y}`} {...at} onClose={() => setAt(null)} />, open];
}

function Menu({ x, y, items, from, onClose }: Open & { onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  useLayoutEffect(() => {
    const el = box.current!;
    // Not "auto": macOS opens a context menu on press, and the release would dismiss it.
    el.showPopover();
    el.style.left = `${Math.min(x, innerWidth - el.offsetWidth - 8)}px`;
    el.style.top = `${Math.min(y, innerHeight - el.offsetHeight - 8)}px`;
    el.querySelector("button")?.focus();
    const away = (e: Event) => {
      if (!(e.target instanceof Node && el.contains(e.target))) close.current();
    };
    const gone = () => close.current();
    addEventListener("pointerdown", away, true);
    addEventListener("wheel", away, true);
    addEventListener("blur", gone);
    addEventListener("resize", gone);
    return () => {
      removeEventListener("pointerdown", away, true);
      removeEventListener("wheel", away, true);
      removeEventListener("blur", gone);
      removeEventListener("resize", gone);
    };
  }, [x, y]);

  return (
    <div
      ref={box}
      popover="manual"
      role="menu"
      className="popover min-w-44 p-1"
      onKeyDown={(e) => {
        const all = [...e.currentTarget.querySelectorAll<HTMLElement>("button:enabled")];
        const now = all.indexOf(document.activeElement as HTMLElement);
        if (e.key === "ArrowDown") all[(now + 1) % all.length]?.focus();
        else if (e.key === "ArrowUp") all[(now - 1 + all.length) % all.length]?.focus();
        else if (e.key === "Escape" || e.key === "Tab") {
          onClose();
          (from instanceof HTMLButtonElement ? from : from.querySelector("button"))?.focus();
        } else return;
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      {items.map((i) => (
        <button
          key={i.label}
          type="button"
          role="menuitem"
          disabled={i.disabled}
          onPointerEnter={(e) => e.currentTarget.focus()}
          onClick={() => {
            onClose();
            i.onSelect();
          }}
          className="flex h-8 w-full items-center px-3 text-left text-[13px] focus:bg-signal focus:text-signal-ink focus:outline-none disabled:opacity-40"
        >
          {i.label}
        </button>
      ))}
    </div>
  );
}
