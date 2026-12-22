import { flushSync } from "react-dom";

// JAMNIK moves like a dachshund: the head sets off at once and the rest of the body catches up.
// Every travelling thing in the app uses these two springs, one for each end.
export const HEAD = { type: "spring", stiffness: 760, damping: 52, mass: 0.8 } as const;
export const TAIL = { type: "spring", stiffness: 300, damping: 34, mass: 0.9 } as const;
export const STILL = { duration: 0 } as const;

/** Tell a surface where the pointer came in, so its fill grows from there. */
export function fillFrom(e: React.PointerEvent<HTMLElement>) {
  const box = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--from", `${e.clientX - box.left}px`);
}

/** Carry a row's title into the next view, where it becomes the heading marked `data-carried`.
 * Only a transform moves, and the view is already there: a view transition would hold the page
 * still while it takes its snapshots. */
export function carry(from: HTMLElement | null, still: boolean, change: () => void) {
  if (still || !from) return change();
  const start = from.getBoundingClientRect();
  const size = parseFloat(getComputedStyle(from).fontSize);
  flushSync(change);
  const to = [...document.querySelectorAll<HTMLElement>("[data-carried]")].find((el) => el.offsetParent !== null);
  if (!to) return;
  const end = to.getBoundingClientRect();
  const scale = size / parseFloat(getComputedStyle(to).fontSize);
  to.animate(
    [
      {
        transformOrigin: "0 0",
        transform: `translate(${start.left - end.left}px, ${start.top - end.top}px) scale(${scale})`,
        opacity: 0.5,
      },
      { transformOrigin: "0 0", transform: "none", opacity: 1 },
    ],
    { duration: 340, easing: "cubic-bezier(0.16, 0.84, 0.28, 1)" },
  );
}
