// Paths for display, with the user's home directory as ~. Core reports home in `initialize`.
let home = "";

export function setHome(dir: string) {
  home = dir.replace(/\/+$/, "");
}

export function tildify(path: string): string {
  if (home && (path === home || path.startsWith(`${home}/`))) return `~${path.slice(home.length)}`;
  return path;
}
