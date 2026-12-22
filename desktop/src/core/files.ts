// Files that an agent's words name: `src/cart.py`, `src/cart.py:42`, or an absolute path into
// the repository. Core says which of them exist (`RunView.named`).

export interface Place {
  path: string;
  line: number;
}

/** The file and line `text` names, when it is one of `named`. `roots` are where the code is. */
export function placeIn(text: string, named: readonly string[], roots: readonly string[]): Place | null {
  let rest = text.trim().replace(/^file:\/\//, "");
  for (const root of roots) if (rest.startsWith(`${root}/`)) rest = rest.slice(root.length + 1);
  const found = /^(.+?)(?:(?::|#L)(\d+)(?:[-:–]L?\d+)*)?$/.exec(rest.replace(/^\.\//, ""));
  if (!found || !named.includes(found[1]!)) return null;
  return { path: found[1]!, line: Math.max(1, Number(found[2] ?? 1)) };
}
