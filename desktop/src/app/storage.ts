export function readLocal(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function saveLocal(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

/** Text the user has not sent yet, by project (or run). It outlives the window: a closed app, a
 * crash, or a restart loses no typing. An unreadable or full store keeps it for this window only. */
export class Drafts<T> extends Map<string, T> {
  private readonly name: string;

  constructor(name: string) {
    super();
    this.name = name;
    try {
      const saved: unknown = JSON.parse(readLocal(name) ?? "[]");
      if (Array.isArray(saved)) for (const [key, value] of saved) super.set(key, value);
    } catch {
      // Not this version's format: start empty.
    }
  }

  override set(key: string, value: T) {
    super.set(key, value);
    this.save();
    return this;
  }

  override delete(key: string) {
    const had = super.delete(key);
    if (had) this.save();
    return had;
  }

  private save() {
    saveLocal(this.name, JSON.stringify([...this]));
  }
}
