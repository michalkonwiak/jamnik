import { type Level, LEVELS } from "../core/help";
import { Glyph } from "../ui/kit";
import { Popover } from "../ui/Popover";
import { Trail } from "../ui/Stretch";

/** How much JAMNIK does with a request, from nothing to the whole way. */
export function HelpMenu({ level, disabled, onPick }: { level: Level; disabled: boolean; onPick: (level: Level) => void }) {
  const at = LEVELS.findIndex((l) => l.level === level);
  return (
    <Popover
      label={`How much JAMNIK does: ${LEVELS[at]!.label}`}
      width={380}
      disabled={disabled}
      triggerClass="flex h-8 items-center gap-2 px-1 text-[13px] font-medium text-ink disabled:opacity-50"
      trigger={
        <>
          <Steps filled={at + 1} />
          <span>{LEVELS[at]!.label}</span>
          <Glyph name="down" size={8} className="text-faint" />
        </>
      }
    >
      {(close) => (
        <Trail>
          <div role="radiogroup" aria-label="How much JAMNIK does" className="flex flex-col py-1.5">
            {LEVELS.map((l, i) => (
              <button
                key={l.level}
                type="button"
                role="radio"
                data-row
                aria-checked={level === l.level}
                onClick={() => {
                  onPick(l.level);
                  close();
                }}
                className="grid w-full grid-cols-[30px_minmax(0,1fr)_12px] gap-x-3 px-4 py-2 text-left"
              >
                <span className="pt-[5px]">
                  <Steps filled={i + 1} />
                </span>
                <span className="flex flex-col">
                  <span className="text-[13px] font-medium">{l.label}</span>
                  <span className="text-[12px] leading-snug text-faint">{l.does}</span>
                </span>
                <span className="pt-[5px]">{level === l.level && <Glyph name="check" size={10} />}</span>
              </button>
            ))}
          </div>
        </Trail>
      )}
    </Popover>
  );
}

/** The dachshund's measure: the more JAMNIK does, the longer it is. */
function Steps({ filled }: { filled: number }) {
  return (
    <svg width={30} height={8} viewBox="0 0 30 8" aria-hidden className="shrink-0">
      {LEVELS.map((_, i) => (
        <rect
          key={i}
          x={i * 8}
          y={i < filled ? 1 : 4}
          width={i < filled ? 8 : 5}
          height={i < filled ? 6 : 1}
          fill={i < filled ? "var(--signal)" : "var(--line-strong)"}
        />
      ))}
    </svg>
  );
}
