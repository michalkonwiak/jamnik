import { type ReactNode, useEffect, useState } from "react";

/** Wide windows show the inspector beside the work; narrow ones slide it over on demand. */
export function useWide(): boolean {
  const query = "(min-width: 1120px)";
  const [wide, setWide] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setWide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return wide;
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
      <div className="min-w-0 flex-1 overflow-y-auto">{main}</div>
      {wide ? (
        open && (
          <aside className="w-[300px] shrink-0 overflow-y-auto border-l border-line bg-surface">
            {inspector}
          </aside>
        )
      ) : (
        open && (
          <>
            <button
              type="button"
              aria-label="Close the inspector"
              className="absolute inset-0 z-10 bg-ink/10"
              onClick={onClose}
            />
            <aside className="rise absolute top-2 right-2 bottom-2 z-20 w-[300px] overflow-y-auto rounded-[12px] border border-line bg-surface shadow-pop">
              {inspector}
            </aside>
          </>
        )
      )}
    </div>
  );
}
