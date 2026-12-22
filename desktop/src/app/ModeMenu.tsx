import { modeInfo, MODES } from "../core/modes";
import type { Mode, Route } from "../core/protocol";
import { Glyph } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Trail } from "../ui/Stretch";

/** What the request will be treated as. Core reads it from the text until the user picks one. */
export function ModeMenu({
  picked,
  route,
  disabled,
  onPick,
}: {
  /** The user's choice; null leaves it to the text. */
  picked: Mode | null;
  route: Route | null;
  disabled: boolean;
  onPick: (mode: Mode | null) => void;
}) {
  const now = picked ?? route?.mode ?? null;
  const label = now ? modeInfo(now).label : "Auto";
  return (
    <Popover
      label={`Mode: ${label}${picked ? "" : ", picked from the text"}`}
      width={360}
      disabled={disabled}
      triggerClass="-ml-1 flex h-8 items-center gap-2 px-1 text-[13px] font-medium text-muted hover:text-ink disabled:opacity-50"
      trigger={
        <>
          <span className={now ? "text-ink" : ""}>{label}</span>
          {!picked && now && <span className="font-normal text-faint">auto</span>}
          <Glyph name="down" size={8} className="text-faint" />
        </>
      }
    >
      {(close) => (
        <Trail>
          <div role="radiogroup" aria-label="Mode" className="flex flex-col py-1.5">
            {[{ mode: null, label: "Auto", does: route ? `${route.reason} Reads the mode from your words.` : "Reads the mode from your words." }, ...MODES.filter((m) => m.mode !== "autopilot")].map(
              (m) => (
                <button
                  key={m.label}
                  type="button"
                  role="radio"
                  data-row
                  aria-checked={picked === m.mode}
                  onClick={() => {
                    onPick(m.mode);
                    close();
                  }}
                  className="grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-3 px-4 py-2 text-left"
                >
                  <span className="pt-[5px]">{picked === m.mode && <Glyph name="check" size={10} />}</span>
                  <span className="flex flex-col">
                    <span className="text-[13px] font-medium">{m.label}</span>
                    <span className="text-[12px] leading-snug text-faint">{m.does}</span>
                  </span>
                </button>
              ),
            )}
          </div>
        </Trail>
      )}
    </Popover>
  );
}
