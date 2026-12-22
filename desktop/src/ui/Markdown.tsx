import { marked, type Token, type Tokens } from "marked";
import { createContext, Fragment, memo, type ReactNode, useContext, useMemo } from "react";

/** Where words lead inside the app, or null for words that lead nowhere. */
export type LinkTo = (words: string) => { title: string; go: () => void } | null;

const Links = createContext<LinkTo>(() => null);
const nowhere: LinkTo = () => null;

/** An agent's reply. Tokens become elements, never HTML: markup in a reply is shown as text, no
 * picture is loaded, and a link shows where it leads instead of going there. */
export const Markdown = memo(function Markdown({ text, link = nowhere }: { text: string; link?: LinkTo }) {
  const tokens = useMemo(() => marked.lexer(text, { gfm: true }), [text]);
  return (
    <Links.Provider value={link}>
      <div className="markdown selectable">{blocks(tokens)}</div>
    </Links.Provider>
  );
});

function Lead({ to, children }: { to: string; children: ReactNode }) {
  const at = useContext(Links)(to);
  if (!at) return children;
  return (
    <button type="button" className="lead" title={at.title} onClick={at.go}>
      {children}
    </button>
  );
}

function blocks(tokens: Token[]): ReactNode {
  return tokens.map((token, i) => <Fragment key={i}>{block(token)}</Fragment>);
}

function block(token: Token): ReactNode {
  switch (token.type) {
    case "space":
    case "def":
      return null;
    case "heading": {
      const { depth, tokens } = token as Tokens.Heading;
      // The page has its own title, so a reply's headings start one level below it.
      const Tag = depth <= 1 ? "h2" : depth === 2 ? "h3" : "h4";
      return <Tag>{inline(tokens)}</Tag>;
    }
    case "paragraph":
      return <p>{inline((token as Tokens.Paragraph).tokens)}</p>;
    case "code":
      return (
        <pre tabIndex={0}>
          <code>{(token as Tokens.Code).text}</code>
        </pre>
      );
    case "blockquote":
      return <blockquote>{blocks((token as Tokens.Blockquote).tokens)}</blockquote>;
    case "hr":
      return <hr />;
    case "list": {
      const list = token as Tokens.List;
      const items = list.items.map((item, i) => <li key={i}>{blocks(item.tokens)}</li>);
      return list.ordered ? <ol start={Number(list.start) || 1}>{items}</ol> : <ul>{items}</ul>;
    }
    case "checkbox":
      return (token as Tokens.Checkbox).checked ? "☑ " : "☐ ";
    case "table": {
      const table = token as Tokens.Table;
      return (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table">
          <table>
            <thead>
              <tr>
                {table.header.map((cell, i) => (
                  <th key={i}>{inline(cell.tokens)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((cell, j) => (
                    <td key={j}>{inline(cell.tokens)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    default:
      return inline([token]);
  }
}

function inline(tokens: Token[] | undefined): ReactNode {
  return tokens?.map((token, i) => <Fragment key={i}>{span(token)}</Fragment>);
}

function span(token: Token): ReactNode {
  const nested = "tokens" in token ? token.tokens : undefined;
  switch (token.type) {
    case "strong":
      return <strong>{inline(nested)}</strong>;
    case "em":
      return <em>{inline(nested)}</em>;
    case "del":
      return <del>{inline(nested)}</del>;
    case "codespan":
      return (
        <Lead to={(token as Tokens.Codespan).text}>
          <code>{(token as Tokens.Codespan).text}</code>
        </Lead>
      );
    case "br":
      return <br />;
    case "link": {
      const { href, text } = token as Tokens.Link;
      return href === text || !/^https?:/.test(href) ? (
        <Lead to={decoded(href)}>{inline(nested)}</Lead>
      ) : (
        <>
          {inline(nested)} <span className="text-faint">({href})</span>
        </>
      );
    }
    case "image":
      return (token as Tokens.Image).text;
    case "escape":
      return (token as Tokens.Escape).text;
    case "text":
      return nested ? inline(nested) : unescape((token as Tokens.Text).text);
    default:
      return token.raw;
  }
}

function decoded(href: string): string {
  try {
    return decodeURI(href);
  } catch {
    return href;
  }
}

const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };
const unescape = (text: string) => text.replace(/&(?:amp|lt|gt|quot|#39);/g, (e) => ENTITIES[e]!);
