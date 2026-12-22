import { FitAddon } from "@xterm/addon-fit";
import { type ITheme, Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { useEffect, useRef } from "react";
import { openShell, type Shell } from "../core/terminal";

/** Colors programs ask for by number. Reds and greens are those of the verdicts. */
const LIGHT = ["#141416", "#b01e35", "#17693d", "#6a4fb3", "#0f3ad9", "#8a2f86", "#0b6a78", "#5d5d65"];
const DARK = ["#55555d", "#ff7f8e", "#63cf97", "#b9a5f5", "#8fb0ff", "#e39be0", "#7fd0dd", "#f3f3f6"];
const NAMES = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"];

function colors(): ITheme {
  const style = getComputedStyle(document.documentElement);
  const of = (name: string) => style.getPropertyValue(name).trim();
  const palette = document.documentElement.dataset.theme === "dark" ? DARK : LIGHT;
  return {
    background: of("--sunken"),
    foreground: of("--ink"),
    cursor: of("--signal"),
    cursorAccent: of("--sunken"),
    selectionBackground: `${of("--signal")}40`,
    ...Object.fromEntries(
      NAMES.flatMap((name, i) => [
        [name, palette[i]!],
        [`bright${name[0]!.toUpperCase()}${name.slice(1)}`, palette[i]!],
      ]),
    ),
  };
}

/** One shell. It lives as long as this is mounted, on screen or not. */
export default function Screen({
  cwd,
  visible,
  onStart,
  onEnd,
  onError,
}: {
  cwd: string;
  visible: boolean;
  onStart: (id: number) => void;
  onEnd: () => void;
  onError: (message: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const shown = useRef<{ term: Terminal; fit: () => void } | null>(null);
  const events = useRef({ onStart, onEnd, onError });
  events.current = { onStart, onEnd, onError };

  useEffect(() => {
    const term = new Terminal({
      fontFamily: '"Martian Mono", ui-monospace, Menlo, monospace',
      fontSize: 11.5,
      lineHeight: 1.35,
      scrollback: 10_000,
      theme: colors(),
      macOptionIsMeta: false,
      cursorBlink: true,
    });
    const fitter = new FitAddon();
    term.loadAddon(fitter);
    term.open(box.current!);
    const fit = () => {
      if (box.current?.offsetHeight) fitter.fit();
    };
    fit();
    shown.current = { term, fit };

    let shell: Shell | null = null;
    let gone = false;
    let waiting = "";
    term.onData((data) => {
      if (shell) shell.write(data);
      else waiting += data;
    });
    term.onResize(({ cols, rows }) => shell?.resize(cols, rows));
    // Output can arrive before `openShell` returns; what was drawn by then is told afterwards.
    let early = 0;
    const began = Date.now();
    openShell(
      cwd,
      term.cols,
      term.rows,
      (bytes) =>
        term.write(bytes, () => {
          if (shell) shell.drawn(bytes.length);
          else early += bytes.length;
        }),
      (code) => {
        if (gone) return;
        // A shell that cannot start would otherwise close its tab before anyone reads why.
        if (code !== 0 && Date.now() - began < 1500)
          events.current.onError(`The shell ended at once, with exit code ${code}. $SHELL says which one it is.`);
        else events.current.onEnd();
      },
    ).then(
      (started) => {
        if (gone) return started.close();
        shell = started;
        if (early) started.drawn(early);
        if (waiting) started.write(waiting);
        started.resize(term.cols, term.rows);
        events.current.onStart(started.id);
      },
      (e: unknown) => !gone && events.current.onError(String(e)),
    );

    const size = new ResizeObserver(fit);
    size.observe(box.current!);
    const theme = new MutationObserver(() => (term.options.theme = colors()));
    theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => {
      gone = true;
      size.disconnect();
      theme.disconnect();
      shell?.close();
      term.dispose();
      shown.current = null;
    };
  }, [cwd]);

  useEffect(() => {
    if (!visible) return;
    shown.current?.fit();
    shown.current?.term.focus();
  }, [visible]);

  return <div ref={box} hidden={!visible} className="min-h-0 flex-1 overflow-hidden pt-1 pb-2 pl-4" />;
}
