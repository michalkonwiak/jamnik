import { useVirtualizer } from "@tanstack/react-virtual";
import { PreferencesContext } from "../app/preferences";
import { useContext, type ReactNode, useMemo, useRef, useState } from "react";

interface OutputProps<T> {
  label: string;
  rows: readonly T[];
  render: (row: T) => ReactNode;
  follow?: boolean;
  tall?: boolean;
}

export function OutputRows<T>({ label, rows, render, follow = false, tall = false }: OutputProps<T>) {
  const viewport = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const list = useVirtualizer({
    count: rows.length,
    getScrollElement: () => viewport.current,
    estimateSize: () => 21,
    overscan: 8,
    enabled: !full,
    anchorTo: "end",
    followOnAppend: follow,
  });
  const scrollable = full || list.getTotalSize() > (list.scrollRect?.height ?? Infinity);

  return (
    <div className="min-w-0">
      <div
        ref={viewport}
        role="region"
        aria-label={label}
        tabIndex={scrollable ? 0 : undefined}
        className={`overflow-auto [overflow-anchor:none] [scrollbar-gutter:stable] ${tall ? "max-h-[max(220px,calc(100vh-210px))]" : "max-h-[52vh]"}`}
      >
        {!full ? (
          <div className="relative" style={{ height: list.getTotalSize() }}>
            {list.getVirtualItems().map((item) => (
              <div
                key={item.key}
                data-index={item.index}
                ref={list.measureElement}
                className="absolute inset-x-0 top-0"
                style={{ transform: `translateY(${item.start}px)` }}
              >
                {render(rows[item.index]!)}
              </div>
            ))}
          </div>
        ) : (
          rows.map((row, i) => <div key={i}>{render(row)}</div>)
        )}
      </div>
      {scrollable && (
        <div className="flex items-center justify-between gap-2 px-1 pt-2 font-sans text-[12px] text-faint select-none">
          <span>{rows.length.toLocaleString()} lines</span>
          <button type="button" className="link hover:text-ink" onClick={() => setFull(!full)}>
            {full ? "Use compact view" : "Show all for selection"}
          </button>
        </div>
      )}
    </div>
  );
}

export function OutputText({ text, label, prose = false }: { text: string; label: string; prose?: boolean }) {
  const { wrap } = useContext(PreferencesContext);
  const lines = useMemo(() => text.split(/\r?\n/), [text]);
  return (
    <div className={prose ? "text-[14px]" : "bg-sunken p-3.5 font-mono text-[11px]"}>
      <div
        className={`output-text selectable leading-[21px] ${wrap ? "whitespace-pre-wrap [overflow-wrap:anywhere]" : "whitespace-pre"}`}
      >
        <OutputRows label={label} rows={lines} follow render={(line) => line || <br />} />
      </div>
    </div>
  );
}
