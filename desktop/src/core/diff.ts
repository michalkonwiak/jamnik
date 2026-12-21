// Unified diff text (from runs.diff) split into files and typed lines for display.

export type LineKind = "add" | "del" | "ctx" | "hunk" | "meta";

export interface DiffLine {
  kind: LineKind;
  text: string;
  old: number | null;
  new: number | null;
}

export interface DiffFile {
  path: string;
  status: "added" | "deleted" | "modified" | "binary";
  added: number;
  removed: number;
  lines: DiffLine[];
}

const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

export function parseDiff(text: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let oldNo = 0;
  let newNo = 0;
  for (const raw of text.split("\n")) {
    if (raw.startsWith("diff --git ")) {
      const path = raw.replace(/^diff --git a\/.* b\//, "");
      file = { path, status: "modified", added: 0, removed: 0, lines: [] };
      files.push(file);
      continue;
    }
    if (!file) continue;
    const hunk = HUNK.exec(raw);
    if (hunk) {
      oldNo = Number(hunk[1]);
      newNo = Number(hunk[2]);
      file.lines.push({ kind: "hunk", text: raw, old: null, new: null });
    } else if (raw.startsWith("new file mode")) file.status = "added";
    else if (raw.startsWith("deleted file mode")) file.status = "deleted";
    else if (raw.startsWith("Binary files")) file.status = "binary";
    else if (file.lines.length === 0) {
      // header lines before the first hunk: index, mode, ---/+++
    } else if (raw.startsWith("+")) {
      file.added++;
      file.lines.push({ kind: "add", text: raw.slice(1), old: null, new: newNo++ });
    } else if (raw.startsWith("-")) {
      file.removed++;
      file.lines.push({ kind: "del", text: raw.slice(1), old: oldNo++, new: null });
    } else if (raw.startsWith("\\")) {
      file.lines.push({ kind: "meta", text: raw, old: null, new: null });
    } else {
      file.lines.push({ kind: "ctx", text: raw.slice(1), old: oldNo++, new: newNo++ });
    }
  }
  return files;
}
