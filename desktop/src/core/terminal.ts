// The user's own shell, run by the Tauri side and not by JAMNIK Core (ADR 0038).
import { Channel, invoke } from "@tauri-apps/api/core";

export interface Shell {
  write: (data: string) => void;
  resize: (cols: number, rows: number) => void;
  /** Say that this much of the output is on screen, so the program may go on. */
  drawn: (bytes: number) => void;
  close: () => void;
}

export async function openShell(
  cwd: string,
  cols: number,
  rows: number,
  onOutput: (bytes: Uint8Array) => void,
  onEnd: (code: number) => void,
): Promise<Shell & { id: number }> {
  const output = new Channel<ArrayBuffer | number[]>((data) => onOutput(new Uint8Array(data)));
  const ended = new Channel<number>(onEnd);
  const id = await invoke<number>("terminal_open", { cwd, cols, rows, output, ended });
  // One write at a time, or fast typing could arrive out of order.
  let last: Promise<unknown> = Promise.resolve();
  return {
    id,
    write: (data) => {
      last = last.then(() => invoke("terminal_write", { id, data })).catch(() => undefined);
    },
    resize: (c, r) => void invoke("terminal_resize", { id, cols: c, rows: r }),
    drawn: (bytes) => void invoke("terminal_drawn", { id, bytes }),
    close: () => void invoke("terminal_close", { id }),
  };
}

/** Whether a program other than the shell is running in it. */
export const isBusy = (id: number) => invoke<boolean>("terminal_busy", { id });
