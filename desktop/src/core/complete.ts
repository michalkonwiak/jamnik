// What the word before the caret asks to complete: a file after `@`, a skill after `$`.

export interface Asked {
  kind: "file" | "skill";
  query: string;
  /** Where the word starts, its sign included. */
  from: number;
}

export function askedAt(text: string, caret: number): Asked | null {
  const found = /(?:^|[\s(])([@$])([^\s@$]*)$/.exec(text.slice(0, caret));
  if (!found) return null;
  const query = found[2]!;
  // `$5` is money and `$HOME` a variable, not the start of a skill's name.
  if (found[1] === "$" && !/^[a-z][\w-]*$|^$/.test(query)) return null;
  return { kind: found[1] === "@" ? "file" : "skill", query, from: caret - query.length - 1 };
}

/** The text with the word replaced, and where the caret goes. */
export function completed(text: string, caret: number, asked: Asked, value: string): { text: string; caret: number } {
  const after = text.slice(caret);
  const put = value + (/^\s/.test(after) ? "" : " ");
  return { text: text.slice(0, asked.from) + put + after, caret: asked.from + put.length };
}
