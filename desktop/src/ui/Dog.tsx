import { AnimatePresence, motion, type MotionValue, useSpring, useTransform } from "motion/react";
import { type CSSProperties, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useMotionPreference } from "../app/preferences";
import { BACK, EYE_DOWN, EYE_RADIUS, EYE_UP, HEAD_DOWN, HEAD_UP, PIT } from "./dog-shape";

// The brand mark, cut behind the prompt on its flank so that the body between the two halves can
// be any length. The parts come from assets/brand/build.py. It stands on the lower edge of its box.
const HIND = "M24 42 V55 Q24 59 28 59 H38 Q40 59 40 57 Q40 51 34 51 L38 43 V42 Z";
const FORE = "M88 40 V43 L90 55 Q90 59 94 59 H102 Q104 59 104 57 Q104 51 98 51 V40 Z";
const BONE = "M0 0h2.5v-2.5h4.5v2.5h8v-2.5h4.5v2.5h2.5v3.5h-2.5v2.5h-4.5v-2.5h-8v2.5h-4.5v-2.5h-2.5z";
const CUT = 64;
export const NATURAL = 128;
/** Pixels of earth: where each starts and how far it flies, in units of the artwork. */
const DIRT = [
  { x: 112, y: 52, dx: 34, dy: -30 },
  { x: 116, y: 54, dx: 24, dy: -44 },
  { x: 110, y: 50, dx: 44, dy: -18 },
  { x: 120, y: 55, dx: 14, dy: -36 },
];

/** `digging` an agent writes, `sniffing` something is being read or checked, `walking` on the way,
 * `glad` it worked, `asleep` nothing to do. */
export type Mood = "still" | "walking" | "sniffing" | "digging" | "glad" | "asleep";

/** The dachshund, as long as the work. `reach` is where its nose is, in pixels from the left;
 * it never gets shorter than itself. Whoever clicks it pets it. */
export function Dog({
  reach = 0,
  height = 48,
  mood = "still",
  bone = false,
  className = "",
  at,
}: {
  reach?: number;
  height?: number;
  mood?: Mood;
  /** It dug something up. */
  bone?: boolean;
  className?: string;
  /** Start here instead of at `reach`, so the first stretch is seen. */
  at?: number;
}) {
  const longer = (px: number) => Math.max(0, px / (height / 64) - NATURAL);
  const still = useMotionPreference();
  const extra = useSpring(longer(at ?? reach), { stiffness: 190, damping: 21, mass: 0.9 });
  const target = longer(reach);
  const [petted, setPetted] = useState(0);
  useEffect(() => {
    if (still) extra.jump(target);
    else extra.set(target);
  }, [still, extra, target]);
  useEffect(() => {
    if (!petted) return;
    const timer = setTimeout(() => setPetted(0), 1100);
    return () => clearTimeout(timer);
  }, [petted]);
  return (
    <DogBody
      extra={extra}
      height={height}
      mood={petted && mood !== "digging" ? "glad" : mood}
      bone={bone}
      hop={petted > 0}
      className={className}
      onPet={() => setPetted(Date.now())}
    />
  );
}

/** The drawing. `extra` is how much longer than a dachshund it is, in units of the artwork. */
export function DogBody({
  extra,
  height,
  mood,
  bone = false,
  hop = false,
  className = "",
  onPet,
}: {
  extra: MotionValue<number>;
  height: number;
  mood: Mood;
  bone?: boolean;
  hop?: boolean;
  className?: string;
  onPet?: () => void;
}) {
  const still = useMotionPreference();
  const down = mood === "digging" || mood === "sniffing";
  const lying = mood === "asleep";
  const bend = useSpring(down ? 1 : lying ? 0.45 : 0, { stiffness: 260, damping: 22 });
  const lie = useSpring(lying ? 1 : 0, { stiffness: 210, damping: 24 });
  useEffect(() => {
    const [to, low] = [down ? 1 : lying ? 0.45 : 0, lying ? 1 : 0];
    if (still) {
      bend.jump(to);
      lie.jump(low);
    } else {
      bend.set(to);
      lie.set(low);
    }
  }, [still, down, lying, bend, lie]);
  // The bar reaches into the neck, so no seam shows when the head moves.
  const back = useTransform(extra, (v) => Math.max(0, v) + 25);
  const head = useTransform(bend, [0, 1], [HEAD_UP, HEAD_DOWN]);
  const eyeX = useTransform(bend, [0, 1], [EYE_UP[0], EYE_DOWN[0]]);
  const eyeY = useTransform(bend, [0, 1], [EYE_UP[1], EYE_DOWN[1]]);
  const sink = useTransform(lie, [0, 1], [0, 13]);
  const legs = useTransform(lie, [0, 1], [1, 0.3]);
  return (
    <svg
      aria-hidden
      height={height}
      width={1}
      className={`dog block overflow-visible ${className}`}
      data-mood={mood}
      data-hop={hop || undefined}
      onPointerDown={onPet}
    >
      <g transform={`scale(${height / 64}) translate(0 5)`} fill="currentColor" fillRule="evenodd">
        <g className="hop">
          <motion.g style={{ scaleY: legs, originY: 1 }}>
            <path className="paw hind" d={HIND} />
          </motion.g>
          <motion.g style={{ y: sink }}>
            <path className="tail-tip" d="M2 8h6v6H2z" />
            <path className="tail-mid" d="M8 14h6v6H8z" />
            <path d={BACK} />
            <motion.rect x={CUT - 0.75} y={25} height={18} width={back} />
          </motion.g>
          <motion.g style={{ x: extra }}>
            {mood === "digging" && <path className="pit" d={PIT} />}
            <motion.g style={{ scaleY: legs, originY: 1 }}>
              {mood === "digging" && <path className="paw far" d={FORE} />}
              <path className="paw fore" d={FORE} />
            </motion.g>
            <motion.g style={{ y: sink }}>
              <g className="head">
                <motion.path d={head} />
                {/* The lid. Asleep it leaves the lower edge of the eye open. */}
                <motion.g style={{ x: eyeX, y: eyeY }}>
                  <circle className="lid" r={EYE_RADIUS + 0.4} />
                </motion.g>
                <AnimatePresence>
                  {bone && (
                    <motion.path
                      className="bone"
                      d={BONE}
                      initial={still ? false : { x: 113, y: 44, rotate: -70, opacity: 0 }}
                      animate={{ x: 111, y: 19.5, rotate: -6, opacity: 1 }}
                      exit={{ opacity: 0, transition: { duration: 0.1 } }}
                      transition={{ type: "spring", stiffness: 240, damping: 15, delay: still ? 0 : 0.35 }}
                    />
                  )}
                </AnimatePresence>
              </g>
              {lying && (
                <g className="dreams">
                  <path d="M124 4h5v1.4l-3 2.6h3v1.4h-5V8l3-2.6h-3z" />
                  <path d="M131 -5h6.4v1.7l-4 3.6h4V2H131V.3l4-3.6h-4z" />
                </g>
              )}
            </motion.g>
            {mood === "digging" &&
              !still &&
              DIRT.map((d, i) => (
                <rect
                  key={d.dx}
                  className="dirt"
                  x={d.x}
                  y={d.y}
                  width={4}
                  height={4}
                  style={{ "--x": `${d.dx}px`, "--y": `${d.dy}px`, animationDelay: `${-i * 160}ms` } as CSSProperties}
                />
              ))}
          </motion.g>
        </g>
      </g>
    </svg>
  );
}

/** True once `quiet` has held for `after` milliseconds. */
export function useIdle(quiet: boolean, after: number) {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    if (!quiet) return;
    const timer = setTimeout(() => setIdle(true), after);
    return () => {
      clearTimeout(timer);
      setIdle(false);
    };
  }, [quiet, after]);
  return idle;
}

/** The width of an element, kept current. */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current!;
    setWidth(el.clientWidth);
    const watch = new ResizeObserver(() => setWidth(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}
