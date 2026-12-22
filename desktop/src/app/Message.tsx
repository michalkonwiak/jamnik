import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { type Ref, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import { call } from "../core/client";
import { type Asked, askedAt, completed } from "../core/complete";
import type { Project } from "../core/protocol";
import { ErrorNote, Glyph } from "../ui/kit";

/** Pictures by id, for showing them while this window is open. A draft keeps only the ids. */
const shown = new Map<string, string>();
const KINDS = "image/png,image/jpeg,image/gif,image/webp";

const read = (file: File) =>
  new Promise<string>((done, failed) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result as string);
    reader.onerror = () => failed(new Error(`${file.name} could not be read`));
    reader.readAsDataURL(file);
  });

/** Adds pictures to a message: picked, pasted, or dropped. */
export function useImages(images: string[], onImages: (next: string[]) => void, refused: string | null) {
  const add = useMutation({
    mutationFn: async (files: File[]) => {
      if (refused) throw new Error(refused);
      const ids: string[] = [];
      for (const file of files) {
        const url = await read(file);
        const { id } = await call("attachments.add", { data: url.slice(url.indexOf(",") + 1) });
        shown.set(id, url);
        ids.push(id);
      }
      return ids;
    },
    onSuccess: (ids) => onImages([...new Set([...images, ...ids])]),
  });
  const take = (list: FileList | null | undefined) => {
    const files = [...(list ?? [])].filter((f) => f.type.startsWith("image/"));
    if (files.length) add.mutate(files);
    return files.length > 0;
  };
  return { take, error: add.error, pending: add.isPending };
}

export function ImageButton({ take }: { take: (list: FileList | null) => boolean }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button
        type="button"
        className="icon-btn"
        aria-label="Add a picture"
        title="Add a picture. You can also paste or drop one."
        onClick={() => input.current?.click()}
      >
        <Glyph name="image" />
      </button>
      <input
        ref={input}
        type="file"
        accept={KINDS}
        multiple
        hidden
        onChange={(e) => {
          take(e.target.files);
          e.target.value = "";
        }}
      />
    </>
  );
}

export function Images({ images, onImages, error }: { images: string[]; onImages: (next: string[]) => void; error: Error | null }) {
  if (!images.length && !error) return null;
  return (
    <div className="flex w-full flex-col gap-2">
      {images.length > 0 && (
        <ul aria-label="Pictures" className="flex flex-wrap gap-2">
          {images.map((id, i) => (
            <li key={id} className="rise relative">
              {shown.has(id) ? (
                <img src={shown.get(id)} alt={`Picture ${i + 1}`} className="h-16 max-w-40 rounded-[3px] object-cover" />
              ) : (
                <span className="flex h-16 items-center bg-sunken px-3 text-[12px] text-muted">Picture {i + 1}</span>
              )}
              <button
                type="button"
                className="icon-btn !absolute -top-2 -right-2 bg-raised shadow-pop"
                aria-label={`Remove picture ${i + 1}`}
                onClick={() => onImages(images.filter((x) => x !== id))}
              >
                <Glyph name="cross" size={8} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <ErrorNote error={error} />
    </div>
  );
}

interface Offer {
  value: string;
  label: string;
  detail: string;
}

/** A field for a message to an agent. `@` offers files, `$` the agent's skills. */
export function MessageField({
  project,
  provider,
  value,
  onChange,
  onPictures,
  onSend,
  label,
  field,
  className,
  box = "",
  ...rest
}: {
  project: Project;
  /** Whose skills to offer. */
  provider: string | null;
  value: string;
  onChange: (text: string) => void;
  /** Takes pasted and dropped pictures; false when there were none. */
  onPictures: (list: FileList | null) => boolean;
  /** ⌘↵, with ⇧ or without. */
  onSend: (shift: boolean) => void;
  label: string;
  field?: Ref<HTMLTextAreaElement | null>;
  className: string;
  /** On the box around the field. */
  box?: string;
  placeholder: string;
  readOnly?: boolean;
  "data-length"?: string;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle<HTMLTextAreaElement | null, HTMLTextAreaElement | null>(field, () => area.current);
  const [asked, setAsked] = useState<Asked | null>(null);
  const [at, setAt] = useState(0);
  const [over, setOver] = useState(false);
  const caret = useRef<number | null>(null);

  const files = useQuery({
    queryKey: ["files", project.root, asked?.query],
    queryFn: () => call("files.search", { repo: project.root, query: asked!.query, limit: 8 }),
    enabled: asked?.kind === "file",
    placeholderData: keepPreviousData,
    staleTime: 5000,
  });
  const skills = useQuery({
    queryKey: ["skills", project.root],
    queryFn: () => call("skills.list", { repo: project.root }),
    enabled: asked?.kind === "skill",
    staleTime: 30_000,
  });
  const offers: Offer[] = !asked
    ? []
    : asked.kind === "file"
      ? (files.data ?? []).map((path) => {
          const cut = path.lastIndexOf("/") + 1;
          return { value: path, label: path.slice(cut), detail: path.slice(0, Math.max(0, cut - 1)) };
        })
      : (skills.data ?? [])
          .filter((s) => (s.agents as string[]).includes(provider ?? "") && s.name.includes(asked.query))
          .slice(0, 8)
          .map((s) => ({ value: `${provider === "claude" ? "/" : "$"}${s.name}`, label: s.name, detail: s.description }));
  const now = Math.min(at, offers.length - 1);

  const look = () => {
    const el = area.current;
    const next = el && el.selectionStart === el.selectionEnd ? askedAt(el.value, el.selectionStart) : null;
    if (next?.query !== asked?.query || next?.kind !== asked?.kind) setAt(0);
    setAsked(next);
  };
  const put = (offer: Offer) => {
    const done = completed(value, area.current!.selectionStart, asked!, offer.value);
    caret.current = done.caret;
    onChange(done.text);
    setAsked(null);
    area.current?.focus();
  };
  // The caret follows the word that was put in, once the field has the new text.
  useLayoutEffect(() => {
    if (caret.current === null) return;
    area.current?.setSelectionRange(caret.current, caret.current);
    caret.current = null;
  }, [value]);

  return (
    <div className={`relative min-w-0 ${box}`}>
      <textarea
        ref={area}
        {...rest}
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={offers.length > 0}
        aria-activedescendant={offers.length ? `offer-${now}` : undefined}
        value={value}
        rows={1}
        spellCheck={false}
        className={`${className} ${over ? "outline-2 outline-dashed outline-signal" : ""}`}
        onChange={(e) => {
          onChange(e.target.value);
          look();
        }}
        onSelect={look}
        onBlur={() => setAsked(null)}
        onPaste={(e) => {
          if (onPictures(e.clipboardData.files)) e.preventDefault();
        }}
        onDragOver={(e) => {
          if (![...e.dataTransfer.items].some((i) => i.kind === "file")) return;
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          setOver(false);
          if (e.dataTransfer.files.length) e.preventDefault();
          onPictures(e.dataTransfer.files);
        }}
        onKeyDown={(e) => {
          if (offers.length && !e.metaKey && !e.nativeEvent.isComposing) {
            const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
            if (step) {
              e.preventDefault();
              setAt((now + step + offers.length) % offers.length);
              return;
            }
            if (e.key === "Enter" || e.key === "Tab") {
              e.preventDefault();
              put(offers[now]!);
              return;
            }
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              setAsked(null);
              return;
            }
          }
          if (e.key !== "Enter" || !e.metaKey) return;
          e.preventDefault();
          onSend(e.shiftKey);
        }}
      />
      {offers.length > 0 && <Offers offers={offers} now={now} anchor={area} onPick={put} />}
    </div>
  );
}

function Offers({
  offers,
  now,
  anchor,
  onPick,
}: {
  offers: Offer[];
  now: number;
  anchor: { current: HTMLTextAreaElement | null };
  onPick: (offer: Offer) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = box.current!;
    if (!el.matches(":popover-open")) el.showPopover();
    const field = anchor.current!.getBoundingClientRect();
    const up = innerHeight - field.bottom < el.offsetHeight + 12;
    el.style.left = `${Math.max(8, Math.min(field.left, innerWidth - el.offsetWidth - 8))}px`;
    el.style.top = up ? `${Math.max(8, field.top - el.offsetHeight - 6)}px` : `${field.bottom + 6}px`;
  });
  return (
    <div ref={box} popover="manual" role="listbox" aria-label="Suggestions" className="popover w-[min(440px,calc(100vw-16px))] py-1">
      {offers.map((o, i) => (
        <div
          key={o.value}
          id={`offer-${i}`}
          role="option"
          data-row
          aria-selected={i === now}
          // Before the field loses the focus.
          onPointerDown={(e) => {
            e.preventDefault();
            onPick(o);
          }}
          className={`flex cursor-default items-baseline gap-3 px-4 py-1.5 text-[13px] ${i === now ? "bg-signal text-signal-ink" : ""}`}
        >
          <span className="shrink-0 font-medium">{o.label}</span>
          <span className={`min-w-0 truncate text-[12px] ${i === now ? "" : "text-faint"}`}>{o.detail}</span>
        </div>
      ))}
    </div>
  );
}
